import os,sys,subprocess
from instagram import *
ig=Instagram(os.environ["IG_TOKEN"].strip()); ig.collega()
def p(n,f):
    try: f(); print("OK",n)
    except Exception as e: print("ERRORE",n,e)
b=sys.argv[1]
v="contenuti/luna-in-auto/reel.mp4"
p("reel+cop",lambda:ig.prepara_reel(v,"Prova tecnica",copertina=b+"/contenuti/luna-in-auto/copertina.jpg"))
p("reel",lambda:ig.prepara_reel(v,"Prova tecnica"))
p("fitball",lambda:ig.prepara_reel("contenuti/sole-fitball/reel.mp4","Prova tecnica"))
def url():
    c=ig._scrivi(ig.id+"/media",media_type="REELS",caption="Prova tecnica",video_url=b+"/"+v)["id"]; ig.attendi(c)
p("video_url",url)
