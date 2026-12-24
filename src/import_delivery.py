"""Local-only Excel import. Build comparable historical simulations from validated inputs.

No geocoding, network, model call, or arbitrary spreadsheet formula evaluation.
"""
from contextlib import closing
from datetime import datetime, UTC
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sqlite3
from zipfile import ZipFile,BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .review_service import ReviewError, prepare_task, encode
from .schedule_evaluator import evaluate_schedule
from .window_review import complete_labels, window_review
from .what_if import FIELDS, context_hash, risks

MAX_BYTES=2_000_000
MAX_STOPS=150
MAX_PACKAGES=1000
MAX_UNPACKED=20_000_000
SHEETS=("任务","站点与顺序","包裹与时段","行驶时间")
HEADERS={
    "任务":("出发时刻（带时区）",),
    "站点与顺序":("站点编号","类型","原方案顺序","新方案顺序"),
    "包裹与时段":("包裹编号","站点编号","服务时间（秒）","时段开始（带时区）","时段结束（带时区）"),
}
CODE=re.compile(r"^[A-Za-z0-9_-]{1,32}$")

def fail(message):
    raise ReviewError(422,message)

def as_code(value,label):
    if not isinstance(value,str) or not CODE.fullmatch(value):
        fail(f"{label}需使用1–32位字母、数字、下划线或连字符（匿名编号）。")
    return value

def instant(value,label):
    if not isinstance(value,str):
        fail(f"{label}需填写文本格式的完整日期、时间和时区，例如 2026-01-01T08:00:00+08:00。")
    try:
        ts=datetime.fromisoformat(value)
        if ts.utcoffset() is None or not 2000<=ts.year<=2100:raise ValueError()
        return ts.astimezone(UTC).isoformat()
    except (ValueError,OverflowError):
        fail(f"{label}时刻无效，必须包含时区。")

def seconds(value,label):
    if type(value) not in (float,int) or not math.isfinite(value) or not 0<=value<=86400:
        fail(f"{label}需为0至86400之间的秒数。")
    if abs(value-round(value,3))>1e-9:fail(f"{label}最多保留3位小数。")
    return round(float(value),3)

def template():
    wb=Workbook();intro=wb.active;intro.title="填写说明"
    instructions=[
        ("配送方案复核 · Excel模板","示例是人工构造的3站测试数据，不代表实际企业。"),
        ("1 任务","填写带时区的出发时刻，文本格式。"),
        ("2 站点与顺序","一个配送站，其余为配送点；两套顺序均从0开始，分别无重复且连续；若暂没有新方案，可复制原顺序后试算。"),
        ("3 包裹与时段","只使用匿名编号。每个配送点至少一个包裹；服务时间为秒；时段可全部留空或填写完整起止。"),
        ("4 行驶时间","提供有方向的全站点行驶时间矩阵（秒），含返站。对角线填0；不同方向可不相同。"),
        ("数据来源","可使用业务系统或地图服务提供的预计行驶时间，本产品不自动查询地图或实时交通。"),
        ("隐私","不要填写姓名、详细地址、联系方式、客户信息或密钥。导入仅保存在本地工作台；发起AI查询时发送匿名化的计算摘要。"),
        ("如何试用","示例可以直接导入。换成自己的匿名数据时，保持工作表名称和列标题；最多150站、1000包裹、2MB。"),
    ]
    for line in instructions:intro.append(line)
    intro.column_dimensions["A"].width=24;intro.column_dimensions["B"].width=100
    records={
      "任务":[HEADERS["任务"],["2026-01-01T08:00:00+08:00"]],
      "站点与顺序":[HEADERS["站点与顺序"],["D","配送站",0,0],["A","配送点",1,2],["B","配送点",2,1]],
      "包裹与时段":[HEADERS["包裹与时段"],["P01","A",120,"2026-01-01T08:00:00+08:00","2026-01-01T08:10:00+08:00"],["P02","B",120,"2026-01-01T08:20:00+08:00","2026-01-01T09:00:00+08:00"]],
      "行驶时间":[["出发站点/到达站点","D","A","B"],["D",0,300,300],["A",300,0,300],["B",300,600,0]],
    }
    for name,rows in records.items():
        ws=wb.create_sheet(name)
        for row in rows:ws.append(row)
        ws.freeze_panes="B2"
        for col in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(col)].width=34 if name in ("任务","包裹与时段") else 21
        for cell in ws[1]:
            cell.fill=PatternFill("solid",fgColor="1E5662");cell.font=Font(color="FFFFFF",bold=True);cell.alignment=Alignment(wrap_text=True,vertical="center")
        ws.row_dimensions[1].height=30
    intro["A1"].font=Font(bold=True,size=15,color="1E5662")
    for row in intro.iter_rows():
        for cell in row:cell.alignment=Alignment(wrap_text=True,vertical="center")
        intro.row_dimensions[row[0].row].height=42
    buf=BytesIO();wb.save(buf);return buf.getvalue()

def read_rows(wb,name,max_rows,max_cols):
    ws=wb[name]
    if ws.max_row is None or ws.max_column is None or ws.max_row>max_rows or ws.max_column>max_cols:
        fail(f"工作表「{name}」超出允许的行列数量。")
    rows=[]
    for cells in ws.iter_rows():
        if any(c.data_type=="f" for c in cells):fail(f"工作表「{name}」不接受公式，请粘贴为值。")
        values=tuple(c.value for c in cells)
        while values and values[-1] is None:values=values[:-1]
        if values:rows.append(values)
    if not rows:fail(f"工作表「{name}」没有数据。")
    return rows

def parse_workbook(content):
    if not isinstance(content,bytes) or not 0<len(content)<=MAX_BYTES:
        fail("请选择2MB以内的 .xlsx 文件。")
    try:
        with ZipFile(BytesIO(content)) as z:
            entries=z.infolist()
            if len(entries)>200 or sum(x.file_size for x in entries)>MAX_UNPACKED:
                fail("表格解压后过大，拒绝导入。")
            if any("vbaproject" in x.filename.lower() or "externallinks" in x.filename.lower() for x in entries):
                fail("不接受含宏或外部链接的表格。")
        wb=load_workbook(BytesIO(content),read_only=True,data_only=False,keep_links=False)
    except ReviewError:raise
    except Exception:fail("文件不是可读取的标准 .xlsx 表格。")
    try:
        if set(wb.sheetnames)-{"填写说明",*SHEETS} or not set(SHEETS)<=set(wb.sheetnames):
            fail("工作表不符合模板：须有任务、站点与顺序、包裹与时段、行驶时间四张表。")
        rows=read_rows(wb,"任务",2,1)
        if len(rows)!=2 or rows[0]!=HEADERS["任务"] or len(rows[1])!=1:fail("任务表须有一个出发时刻。")
        depart=instant(rows[1][0],"任务出发")
        rows=read_rows(wb,"站点与顺序",MAX_STOPS+1,4)
        if rows[0]!=HEADERS["站点与顺序"]:fail("站点与顺序表列标题不符。")
        stops=[];seen=set()
        for i,row in enumerate(rows[1:],2):
            if len(row)!=4:fail(f"站点表第{i}行缺少必填字段。")
            code,kind,a,b=row;code=as_code(code,f"站点表第{i}行编号")
            if code in seen or kind not in ("配送站","配送点") or type(a) is not int or type(b) is not int:
                fail(f"站点表第{i}行：编号重复、类型错误或顺序不是整数。")
            seen.add(code);stops.append([code,kind,a,b])
        n=len(stops)
        if not 2<=n<=MAX_STOPS or sum(s[1]=="配送站" for s in stops)!=1:
            fail("需要1个配送站和至少1个配送点，最多150站。")
        if any(set(s[i] for s in stops)!=set(range(n)) for i in (2,3)):
            fail("原方案与新方案的顺序均须从0开始、连续且无重复。")
        if any(s[2]!=0 or s[3]!=0 for s in stops if s[1]=="配送站"):
            fail("两套方案必须从同一个配送站（顺序0）出发。")
        stops.sort(key=lambda x:x[2]);depot=stops[0][0];ids=[s[0] for s in stops]
        rows=read_rows(wb,"包裹与时段",MAX_PACKAGES+1,5)
        if rows[0]!=HEADERS["包裹与时段"]:fail("包裹与时段表列标题不符。")
        packages=[];pids=set();serviced=set()
        for i,row in enumerate(rows[1:],2):
            if not 3<=len(row)<=5:fail(f"包裹表第{i}行缺少包裹、站点或服务时间。")
            pid,code,service,lo,hi=(*row,*([None]*(5-len(row))))
            pid=as_code(pid,f"包裹表第{i}行编号")
            if pid in pids or code not in seen or code==depot:fail(f"包裹表第{i}行编号重复或站点无效。")
            pids.add(pid);serviced.add(code);service=seconds(service,f"包裹表第{i}行服务时间")
            if (lo is None)!=(hi is None):fail(f"包裹表第{i}行时段需成对填写或同时留空。")
            if lo is not None:
                lo=instant(lo,f"包裹表第{i}行时段开始");hi=instant(hi,f"包裹表第{i}行时段结束")
                if lo>=hi:fail(f"包裹表第{i}行时段无效，开始必须早于结束。")
                if any(abs((datetime.fromisoformat(x)-datetime.fromisoformat(depart)).total_seconds())>7*86400 for x in (lo,hi)):
                    fail(f"包裹表第{i}行时段距出发超过7天，请检查日期和时区。")
            packages.append([pid,code,service,lo,hi])
        if serviced!=set(ids[1:]):fail("每个配送点至少需要一个包裹记录。")
        packages.sort(key=lambda x:x[0])
        rows=read_rows(wb,"行驶时间",MAX_STOPS+1,MAX_STOPS+1)
        header=rows[0]
        if len(header)!=n+1 or header[0]!="出发站点/到达站点" or set(header[1:])!=seen or len(set(header[1:]))!=n:
            fail("行驶时间表的列编号必须覆盖全部站点，各出现一次。")
        matrix={}
        for i,row in enumerate(rows[1:],2):
            if len(row)!=n+1 or row[0] not in seen or row[0] in matrix:
                fail(f"行驶时间表第{i}行：缺少数值或站点行编号无效。")
            matrix[row[0]]={col:seconds(v,f"行驶时间表第{i}行") for col,v in zip(header[1:],row[1:],strict=True)}
            if matrix[row[0]][row[0]]!=0:fail("行驶时间矩阵对角线必须为0。")
        if set(matrix)!=seen:fail("行驶时间矩阵缺少站点行。")
        return {"departure":depart,"stops":stops,"packages":packages,"matrix":{k:{j:matrix[k][j] for j in ids} for k in ids}}
    finally:wb.close()

def make_case(data,dataset_version):
    # Raw identifiers are used only in this local store. The review and model use generic labels.
    identity=hashlib.sha256(encode(data).encode()).hexdigest()
    code="U"+identity[:12].upper()
    depart=datetime.fromisoformat(data["departure"])
    sequence=[s[0] for s in data["stops"]]
    depot=sequence[0]
    proposed=[s[0] for s in sorted(data["stops"],key=lambda s:s[3])]
    by={k:{"packages":{},"package_time_windows":{}} for k in sequence}
    for pid,stop,sec,lo,hi in data["packages"]:
        by[stop]["packages"][pid]={"planned_service_time_seconds":sec}
        if lo is not None:by[stop]["package_time_windows"][pid]=(datetime.fromisoformat(lo),datetime.fromisoformat(hi))
    for detail in by.values():
        ranges=list(detail["package_time_windows"].values())
        overlap=(max(r[0] for r in ranges),min(r[1] for r in ranges)) if ranges else None
        detail["has_empty_time_window_intersection"]=bool(overlap and overlap[0]>overlap[1])
        detail["time_window_intersection"]=None if detail["has_empty_time_window_intersection"] else overlap
    task={"route_id":"import-"+identity,"departure_datetime_utc":depart,"station_id":depot,
          "ordered_stops":sequence,"stops":{s:{} for s in sequence},"travel_matrix":data["matrix"],"packages_by_stop":by}
    original=evaluate_schedule(task,sequence);suggested=evaluate_schedule(task,proposed)
    names={s:("配送站" if i==0 else f"站点 {i:02}") for i,s in enumerate(sequence)}
    old,new=risks(original),risks(suggested)
    pkg_names={pair:f"包裹 {i:02}" for i,pair in enumerate(sorted(new-old),1)}
    for i,pair in enumerate(sorted(old|new),1):pkg_names.setdefault(pair,f"既有风险包裹 {i:02}")
    witness=[]
    for s,p in sorted(new-old):
        detail=suggested["stop_details"][s];v=detail["window_violations"][p]
        witness.append({"stop":names[s],"package":pkg_names[s,p],"reason":v["reason"],"window":[x.isoformat() for x in v["time_window"]],
                        "historical_service":original["stop_details"][s]["service_start_datetime_utc"].isoformat(),
                        "service":detail["service_start_datetime_utc"].isoformat()})
    waiting=[]
    for s,detail in suggested["stop_details"].items():
        before=original["stop_details"][s]["waiting_seconds"]
        if before!=detail["waiting_seconds"]:
            waiting.append({"stop":names[s],"historical":before,"suggested":detail["waiting_seconds"],"arrival":detail["arrival_datetime_utc"].isoformat(),"service":detail["service_start_datetime_utc"].isoformat()})
    waiting.sort(key=lambda r:(-abs(r["suggested"]-r["historical"]),r["stop"]))
    context=context_hash(task)
    case={"id":code,"title":"本地导入路线 "+code[-6:],"version":code+" · 1","source":"用户本地Excel输入 · 同源模拟",
        "route_id":task["route_id"],"date":depart.date().isoformat(),"stops":len(sequence),"packages":len(data["packages"]),
        "historical":{k:original[k] for k in FIELDS},"suggested":{k:suggested[k] for k in FIELDS},
        "returns":{"historical":original["return_datetime_utc"].isoformat(),"suggested":suggested["return_datetime_utc"].isoformat()},
        "new_risk":len(witness),"new_risk_stops":len({r["stop"] for r in witness}),"risk":witness,"waiting":waiting,
        "history_review":None,"block_reason":None,"expected_stops":sorted(names[s] for s in sequence[1:]),
        "departure":depart.isoformat(),"imported":True,
        "import_mapping":{"stations":{v:k for k,v in names.items()},"risk_packages":{v:p for (s,p),v in pkg_names.items()}},
        "proof":{}}
    for side,order,r in (("historical",sequence,old),("suggested",proposed,new)):
        case["proof"][side]={"context":context,"order":[names[s] for s in [*order,depot]],"risks":[[names[s],pkg_names[s,p]] for s,p in sorted(r)]}
    case["window_review"] = window_review(task, original, suggested, names, complete_labels(task, pkg_names))
    prepared=prepare_task(case,dataset_version)
    if not all(prepared["valid"].values()):fail("导入后的两套方案未通过独立校验，未保存。")
    return prepared,task

class ImportStore:
    def __init__(self,path):
        self.path=Path(path)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS review_imports (task_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(p) for (p,) in db.execute("SELECT payload FROM review_imports ORDER BY task_id")]
    def save(self,task_id,data):
        payload=encode(data)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            previous=db.execute("SELECT payload FROM review_imports WHERE task_id=?",(task_id,)).fetchone()
            if previous:
                if previous[0]!=payload:raise ReviewError(409,"任务编号冲突，未保存。")
                return False
            db.execute("INSERT INTO review_imports VALUES (?,?)",(task_id,payload))
            return True
