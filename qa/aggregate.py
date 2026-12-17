"""Integration exercise for seven simultaneous synthetic HTTP sessions, not devices."""
from pathlib import Path as P
import sys,json,threading,http.client,concurrent.futures
sys.path.insert(0,str(P(__file__).resolve().parents[1]/'backend'))
from console import make_servers
from coordinator import LABEL_PLATFORMS
admin,device,_=make_servers()
for srv in [admin,device]:threading.Thread(target=srv.serve_forever,daemon=True).start()
def api(s,path,body=None,token=None):
 c=http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=6)
 try:
  headers={'Content-Type':'application/json'}
  if token:headers['Authorization']='Bearer '+token
  if s is admin:headers['X-Kidfw-Lab']='1'
  c.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers);r=c.getresponse();assert r.status==200,(path,r.status);return json.loads(r.read())
 finally:c.close()
def pair(entry):
 name,platform=entry;invite=api(admin,'/api/invite',{'platform':platform,'label':name});p=api(device,'/v1/pair',{'code':invite['code'],'platform':platform});assert p['label']==name and p['policy']['revision']==1;return p['token']
def expect(stage,revision,status):
 s=api(admin,'/api/state');assert len(s['devices'])==7 and s['policy']['revision']==revision and all(v['status']==status for v in s['devices']);assert {v['label'] for v in s['devices']}==set(LABEL_PLATFORMS);print(stage,revision,status,len(s['devices']));return s['policy']
try:
 with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
  tokens=list(pool.map(pair,LABEL_PLATFORMS.items()));assert len(set(tokens))==7
  for revision,rule in [(1,'limit'),(2,'allow'),(3,'limit')]:
   expect('awaiting ack',revision,'pending')
   def update(token):
    p=api(device,'/v1/sync',{},token)['policy'];assert p['revision']==revision and p['services']['facebook']==rule;assert api(device,'/v1/ack',{'revision':revision},token)=={'ok':True}
   list(pool.map(update,tokens));policy=expect('all acknowledged',revision,'synced')
   if revision==1:
    policy['services']['facebook']='allow';api(admin,'/api/publish',{'policy':policy,'expectedRevision':1})
   elif revision==2:api(admin,'/api/rollback',{'expectedRevision':2})
  list(pool.map(lambda t:api(device,'/v1/unpair',{},t),tokens));expect('cleanup',3,'revoked')
finally:
 for s in (admin,device):s.shutdown();s.server_close()
