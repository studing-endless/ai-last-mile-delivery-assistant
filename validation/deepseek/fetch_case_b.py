"""Extract one anonymized route from Amazon's publicly available data using HTTP byte ranges."""
import argparse, hashlib, json
from pathlib import Path
from urllib.request import Request, urlopen

BASE="https://amazon-last-mile-challenges.s3.us-west-2.amazonaws.com/almrrc2021/almrrc2021-data-training/model_build_inputs/"
ROUTE="RouteID_00143bdd-0a6b-49ec-bb35-36593d303e77"
FILES={"route_data":65536,"actual_sequences":65536,"package_data":2097152,"travel_times":2097152}
def main():
    ap=argparse.ArgumentParser();ap.add_argument("directory",type=Path);a=ap.parse_args()
    a.directory.mkdir(parents=True,exist_ok=True)
    provenance={}
    for name,size in FILES.items():
        url=BASE+name+".json"
        with urlopen(Request(url,headers={"Range":f"bytes=0-{size-1}"}),timeout=30) as response:
            if response.status != 206 or not response.headers.get("Content-Range","").startswith(f"bytes 0-{size-1}/"):
                raise ValueError("服务器没有按请求返回有限字节范围")
            block=response.read(size+1)
            if len(block)!=size: raise ValueError("数据长度不符")
            etag=response.headers.get("ETag")
        text=block.decode("utf-8"); prefix="{"+json.dumps(ROUTE)+": "
        if not text.startswith(prefix): raise ValueError("首条路线与预期不符")
        value,end=json.JSONDecoder().raw_decode(text,len(prefix))
        data=json.dumps({ROUTE:value}).encode("utf-8")
        file=a.directory/(name+".json");file.write_bytes(data)
        provenance[name]=dict(url=url,etag=etag,range=f"bytes=0-{size-1}",record_end=end,extracted_sha256=hashlib.sha256(data).hexdigest())
    (a.directory/"provenance.json").write_text(json.dumps(provenance,indent=2),encoding="utf-8")
if __name__=="__main__":main()
