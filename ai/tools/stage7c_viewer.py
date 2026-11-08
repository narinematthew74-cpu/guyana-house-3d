"""Explicit local research viewer. No project repository, inference or training routes."""
from pathlib import Path
import sys,json,argparse,secrets,threading
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump
from ghai.realworld.stage7c_instances import InstanceDocument
from ghai.realworld.stage7c_review import start,apply,save_new,load
W=ROOT/'.verification/stage7c'

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--cohort',choices=['development','regression','final'],default='development');parser.add_argument('--index',type=int,default=3);parser.add_argument('--session',default='manual-review');a=parser.parse_args()
    if not a.session.replace('-','').isalnum():raise ValueError('Simple private session name required')
    folder=W/'reviews'/a.session;folder.mkdir(parents=True,exist_ok=False)
    document=InstanceDocument.model_validate(read(W/(a.cohort+'-instances')/f'{a.index:03}'/'identity.json'))
    row=read(W/(a.cohort+'.json'))['rows'][a.index]
    base=(W/'final' if a.cohort=='final' else ROOT/'.verification/stage7b'/('final' if a.cohort=='regression' else 'development'))/f'{a.index:03}'
    results=read(base/'results.json');lock=threading.Lock();state=start(document);token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,code,data,kind='application/json'):
            self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data if isinstance(data,bytes) else json.dumps(data,allow_nan=False).encode())
        def authorized(self):
            parsed=urlparse(self.path)
            credential=self.headers.get('X-Research-Token') or parse_qs(parsed.query).get('token',[''])[0]
            return secrets.compare_digest(credential,token) and self.headers.get('Host')==f'127.0.0.1:{server.server_port}'
        def do_GET(self):
            if not self.authorized():return self.send(403,{'error':'Private local research session required'})
            path=urlparse(self.path).path
            if path=='/':return self.send(200,(ROOT/'ai/experiments/stage7c/viewer.html').read_bytes(),'text/html; charset=utf-8')
            if path=='/viewer.js':return self.send(200,(W/'viewer.js').read_bytes(),'application/javascript')
            if path=='/image':return self.send(200,Path(row['image']['file']).read_bytes(),'image/png')
            if path=='/state':
                with lock:return self.send(200,{'state':state,'imageSize':[row['image']['width'],row['image']['height']],
                    'comparisons':{k:{'house':v['house'],'context':v['context']} for k,v in results['outputs'].items()},'sourceId':row['sourceId']})
            return self.send(404,{'error':'Unknown research resource'})
        def do_POST(self):
            nonlocal state
            if not self.authorized():return self.send(403,{'error':'Private local research session required'})
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=16000000:raise ValueError('Bounded JSON request required')
                request=json.loads(self.rfile.read(length));action=request['action']
                with lock:
                    if action=='save':
                        name=f'snapshot-{len(list(folder.glob("snapshot-*.json"))):04}.json';save_new(folder/name,state);return self.send(200,{'saved':name,'state':state})
                    if action=='reload':
                        files=sorted(folder.glob('snapshot-*.json'))
                        if not files:raise ValueError('Save a research snapshot first')
                        state=load(files[-1])
                    else:state=apply(state,action,request.get('ids',[]),request.get('line'),request.get('stage3Store'))
                    return self.send(200,{'state':state})
            except (ValueError,KeyError,TypeError) as error:return self.send(400,{'error':str(error)})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    dump(folder/'session.json',{'url':f'http://127.0.0.1:{server.server_port}/?token={token}','port':server.server_port,'researchOnly':True})
    print('Private research viewer ready. Session descriptor:',folder/'session.json',flush=True)
    server.serve_forever()

if __name__=='__main__':main()
