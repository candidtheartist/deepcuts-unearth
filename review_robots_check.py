import sys, re, urllib.parse, concurrent.futures
sys.path.insert(0, ".")
import build_feed as b
def google(lines, ua, url):
    # RFC 9309: group matching ua (product token), else *; longest match, allow wins ties; wildcards
    groups=[]; cur=None; last_ua=False
    for raw in lines:
        line=raw.split("#",1)[0].strip()
        if ":" not in line: continue
        k,v=[x.strip() for x in line.split(":",1)]; k=k.lower()
        if k=="user-agent":
            if not last_ua: cur={"ua":[],"rules":[]}; groups.append(cur)
            cur["ua"].append(v.lower()); last_ua=True
        elif k in("allow","disallow") and cur is not None:
            cur["rules"].append((k,v)); last_ua=False
        else: last_ua=False
    tok="deepcutsunearth"
    mine=[g for g in groups if tok in g["ua"]] or [g for g in groups if "*" in g["ua"]]
    rules=[r for g in mine for r in g["rules"]]
    p=urllib.parse.urlsplit(url); path=(p.path or "/")+("?"+p.query if p.query else "")
    best=None
    for k,v in rules:
        if not v: continue
        rx="^"+re.escape(v).replace(r"\*",".*").replace(r"\$","$")
        if v.endswith("$"): rx=rx[:-2]+"$"
        if re.match(rx,path):
            if best is None or len(v)>len(best[1]) or (len(v)==len(best[1]) and k=="allow"): best=(k,v)
    return best is None or best[0]=="allow"
urls=sorted({s["feed"] for s in b.SOURCES+b.SONG_SOURCES})
def check(u):
    site="{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(u))
    try:
        txt=b.fetch(site+"/robots.txt",accept="text/plain,*/*").decode(errors="replace").splitlines(); st="200"
    except b.FetchError as e: txt=[]; st=str(e.status)
    except Exception as e: txt=[]; st="ERR"
    py=b.allowed(u)
    g= google(txt,b.USER_AGENT,u) if st=="200" else (st not in("401","403","0","ERR") and not st.startswith("5"))
    return u,st,py,g
with concurrent.futures.ThreadPoolExecutor(8) as ex:
    for u,st,py,g in ex.map(check,urls):
        flag="" if py==g else "  <-- MISMATCH"
        print(st,"py=",py,"rfc=",g,u,flag)
print("checked",len(urls))
