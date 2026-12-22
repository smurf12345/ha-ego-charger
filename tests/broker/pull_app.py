import zstandard,json,sys,urllib.request,tarfile,io,hashlib
out=sys.argv[1]; R='home-assistant/app-mosquitto'; tag='7.1.3'
tok=json.load(urllib.request.urlopen(f'https://ghcr.io/token?scope=repository:{R}:pull'))['token']
def get(p,acc='*/*'):
    r=urllib.request.Request(f'https://ghcr.io/v2/{R}/{p}',headers={'Authorization':'Bearer '+tok,'Accept':acc})
    return urllib.request.urlopen(r).read()
A='application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json,application/vnd.oci.image.manifest.v1+json,application/vnd.docker.distribution.manifest.v2+json'
m=json.loads(get('manifests/'+tag,A))
if 'manifests' in m:
    d=[x['digest'] for x in m['manifests'] if x['platform']['architecture']=='amd64'][0]; m=json.loads(get('manifests/'+d,A))
print('image id',m['config']['digest'])
for l in m['layers']:
    b=get('blobs/'+l['digest']); assert 'sha256:'+hashlib.sha256(b).hexdigest()==l['digest']
    if b[:4]==b'\x28\xb5\x2f\xfd': b=zstandard.ZstdDecompressor().stream_reader(io.BytesIO(b)).read()
    t=tarfile.open(fileobj=io.BytesIO(b)); n=0
    for x in t:
        if x.isdev() or '/.wh.' in '/'+x.name: continue
        try: t.extract(x,out,filter='tar'); n+=1
        except Exception as e: print('skip',x.name,type(e).__name__)
    print(l['digest'][:19],len(b)>>10,'KB',n)
