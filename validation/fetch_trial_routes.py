"""Extract the first three public routes. No full dataset download or raw data commit."""
import argparse,hashlib,json
from pathlib import Path
from urllib.request import Request,urlopen
BASE="https://amazon-last-mile-challenges.s3.us-west-2.amazonaws.com/almrrc2021/almrrc2021-data-training/model_build_inputs/"
SIZES={"route_data":1048576,"actual_sequences":262144,"package_data":8388608,"travel_times":16777216}

def main(directory):
    directory.mkdir(parents=True,exist_ok=True)
    ids=None;proof={}
    for file,size in SIZES.items():
        url=BASE+file+".json"
        with urlopen(Request(url,headers={"Range":f"bytes=0-{size-1}"}),timeout=40) as r:
            if r.status!=206 or not r.headers.get("Content-Range","").startswith(f"bytes 0-{size-1}/"):raise ValueError("expected finite HTTP range")
            raw=r.read(size+1)
            if len(raw)!=size:raise ValueError("unexpected transfer size")
            etag=r.headers.get("ETag")
        text=raw.decode("utf8",errors="ignore");decoder=json.JSONDecoder();pos=1;out={}
        for _ in range(3):
            pos=next(i for i in range(pos,len(text)) if not text[i].isspace() and text[i]!=",")
            key,pos=decoder.raw_decode(text,pos)
            pos=next(i for i in range(pos,len(text)) if not text[i].isspace() and text[i]!=":")
            obj,pos=decoder.raw_decode(text,pos);out[key]=obj
        if ids is None:ids=list(out)
        if list(out)!=ids:raise ValueError("route order not consistent across sources")
        data=json.dumps(out).encode();(directory/(file+".json")).write_bytes(data)
        proof[file]={"source":url,"range":f"0-{size-1}","etag":etag,"sha256":hashlib.sha256(data).hexdigest()}
    (directory/"provenance.json").write_text(json.dumps({"ids":ids,"files":proof},indent=2))
    print("IDs",ids)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("directory",type=Path);main(ap.parse_args().directory)
