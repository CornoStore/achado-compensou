#!/usr/bin/env python3
"""Robô Achado Compensou: lê canais públicos do Telegram, filtra promoções
Magalu com desconto, troca o link pelo de afiliado e posta no grupo.
Não usa IA nem o plano do Muse. Postagem via webhook do Zapier
(ZAPIER_WEBHOOK_URL no arquivo .env ao lado) ou, sem webhook, só registra."""
import html, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

BASE = Path(__file__).parent
CANAIS = ["lobaodaspromocoes","descontador","seleofertas","ofertas_brazil","urubupromo","achadinhosdobrunocasa","promobit","pelando","nerdofertas","achadinhosshopee","ofertasamazonbrasil"]
CHAT = -1005641529028
LOJA = "magazineachadocompensou"
ESTADO = BASE/"estado.json"
LOG = BASE/"robo.log"

def log(*a):
    msg = time.strftime("%Y-%m-%d %H:%M:%S")+" "+" ".join(str(x) for x in a)
    print(msg); LOG.open("a").write(msg+"\n")

def env():
    d=dict(os.environ)
    p=BASE/".env"
    if p.exists():
        for l in p.read_text().splitlines():
            if "=" in l and not l.startswith("#"):
                k,v=l.split("=",1); d[k.strip()]=v.strip()
    return d

def fetch(canal):
    req=urllib.request.Request(f"https://t.me/s/{canal}",headers={"User-Agent":"Mozilla/5.0"})
    try:
        return urllib.request.urlopen(req,timeout=30).read().decode("utf-8","ignore")
    except Exception as e:
        partial=getattr(e,"partial",b"")
        if partial: return partial.decode("utf-8","ignore")
        raise

def parse(pagina):
    posts=[]
    for bloco in re.split(r'tgme_widget_message_wrap',pagina)[1:]:
        m=re.search(r'data-post="([^"]+)"',bloco)
        if not m: continue
        fotos=re.findall(r"background-image:url\('([^']+)'\)",bloco)
        foto=next((f for f in fotos if 'telesco' in f or 'cdn' in f),None)
        foto=type('M',(),{'group':lambda self,i=1,f=foto:f})() if foto else None
        texto=re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>',bloco,re.S)
        links=re.findall(r'href="(https?://[^"]+)"',bloco)
        t=""
        if texto:
            t=re.sub(r'<br\s*/?>','\n',texto.group(1))
            t=html.unescape(re.sub(r'<[^>]+>','',t)).strip()
        posts.append({"id":m.group(1),"foto":foto.group(1) if foto else None,"texto":t,"links":links})
    return posts

ML_WORD="fetdt"; ML_TOOL="93060153"; SHOPEE_ID="an_18307551339"
def resolver(url):
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req,timeout=20) as r:
            final=r.geturl()
            if any(x in final for x in ["vouu.cc","compre.link","ofertas.seletronic","descontador.com.br","ofertou.ai","nerdofertas.com"]):
                # Encurtador sem redirect HTTP (meta/JS): destino esta no HTML.
                corpo=r.read(300000).decode("utf-8","ignore")
                m=re.search(r'https?://[^"\'<> ]*(?:magazineluiza|magazinevoce|mercadolivre|shopee|amazon)\.com\.br[^"\'<> ]*',corpo)
                if m: return html.unescape(m.group(0))
            return final
    except urllib.error.HTTPError as e:
        # Loja (Magalu) responde 403 p/ robo depois do redirect do
        # encurtador: a URL final ja e o produto. Voltar ao encurtador
        # fazia todo item Magalu cair em sem_link_afiliado.
        return e.geturl() or url
    except Exception: return url
def link_afiliado(links):
    links=[resolver(l) if any(x in l for x in ["vouu.cc","compre.link","link.amazon","ofertas.seletronic","descontador.com.br","ofertou.ai","shope.ee","nerdofertas.com"]) else l for l in links]
    for l in links:
        if "meli.la/" in l or "mercadolivre.com.br" in l:
            final=resolver(l) if "meli.la/" in l else l
            m=re.search(r'[?&]ref=([^&]+)',final)
            if m:
                return f"https://www.mercadolivre.com.br/social/{ML_WORD}?matt_word={ML_WORD}&matt_tool={ML_TOOL}&forceInApp=true&ref={m.group(1)}"
            base=final.split("?")[0]
            if "/p/" in base or "produto.mercadolivre" in base \
               or re.search(r'MLB-?\d+',base):
                return f"{base}?matt_word={ML_WORD}&matt_tool={ML_TOOL}"
        if "s.shopee.com.br" in l or "shopee.com.br" in l:
            final=resolver(l) if "s.shopee" in l else l
            m=re.search(r'shopee\.com\.br/(?:opaanlp|product)/(\d+)/(\d+)',final) or re.search(r'-i\.(\d+)\.(\d+)',final)
            if m:
                return (f"https://shopee.com.br/product/{m.group(1)}/{m.group(2)}"
                        f"?utm_medium=affiliates&utm_source={SHOPEE_ID}&utm_campaign=id_achadocompensou&utm_content=----")
        if "amazon.com.br" in l or "amzn.to" in l or "amzlink" in l:
            final=resolver(l) if "amzn.to" in l or "amzlink" in l else l
            m=re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})',final)
            if m:
                return f"https://www.amazon.com.br/dp/{m.group(1)}?tag=achadocompens-20"
    return link_magalu(links)
def link_magalu(links):
    for l in links:
        if "magazineluiza.com.br" in l and "/p/" in l:
            return re.sub(r'https?://[^/]*magazineluiza\.com\.br',
                          f"https://www.magazinevoce.com.br/{LOJA}",l.split("?")[0])
        if "magazinevoce.com.br" in l and "/p/" in l:
            return re.sub(r'magazinevoce\.com\.br/magazine[^/]+',
                          f"magazinevoce.com.br/{LOJA}",l.split("?")[0])
    return None

def preco(texto):
    m=re.findall(r'R\$\s*([\d\.]+(?:,\d{2})?)',texto)
    if not m:
        # urubupromo escreve "por 94,00 à vista" sem R$: sem isso o item
        # era pulado para sempre (preço obrigatório) e a fonte não postava.
        # "por 1.599 em 12x" (milhar sem centavos) tambem e preco.
        m=re.findall(r'\bpor\s+(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+,\d{2})\b',texto,re.I)
    if not m:
        # descontador escreve "DE 104,90 | POR 67 no Pix" (inteiro sem
        # centavos, sem R$): sem isso o item caia em sem_preco para sempre.
        par=re.search(r'\bde\s+(\d{1,3}(?:\.\d{3})*(?:,\d{2})?)\s*\|\s*por\s+(\d+(?:,\d{2})?)\b',texto,re.I)
        if par: m=[par.group(1),par.group(2)]
        else:
            m=re.findall(r'\bpor\s+(\d+)\s+(?:no pix|à vista|a vista)\b',texto,re.I)
            if not m:
                # descontador tambem escreve so "POR 18" (inteiro sozinho na
                # linha, sem R$/Pix/DE): sem isso caia em sem_preco.
                m=re.findall(r'^\s*\W{0,4}por\s+(\d+)\s*$',texto,re.I|re.M)
    vals=[float(x.replace(".","").replace(",",".")) for x in m]
    pct=re.search(r'(\d{1,2})\s*%\s*(?:off|de desconto)?',texto,re.I)
    return vals,(int(pct.group(1)) if pct else None)

def montar(post,link):
    linhas=[l.strip() for l in post["texto"].splitlines() if l.strip() and "http" not in l]
    nome=linhas[0][:110] if linhas else "Promoção"
    if len(linhas)>=2:
        # urubu/lobão: 1ª linha é chamada em caixa alta, produto vem na 2ª.
        letras=[c for c in linhas[0] if c.isalpha()]
        if letras and sum(c.isupper() for c in letras)/len(letras)>0.7 \
           and not re.search(r'R\$|cupom',linhas[1],re.I):
            nome=linhas[1][:110]
    nome=nome.strip("*➡️ ").strip()
    vals,pct=preco(post["texto"])
    if len(vals)>=2 and max(vals)>min(vals):
        de,por=max(vals),min(vals); pct=pct or round((1-por/de)*100)
        linha=f"💵 <s>De R$ {de:,.2f}</s>\n🔥 Por <b>R$ {por:,.2f}</b> (-{pct}%)".replace(",","X").replace(".",",").replace("X",".")
    elif vals:
        linha=f"💵 <b>R$ {vals[0]:,.2f}</b>".replace(",","X").replace(".",",").replace("X",".")
        if pct: linha+=f" (-{pct}%)"
    else:
        linha="💵 Confira o preço no link"
    cupom=re.search(r'cupom[:\s]*([A-Z0-9]{4,20})',post["texto"],re.I)
    cap=f"ESSA COMPENSOU 🔥\n\n{nome}\n\n{linha}\n"
    if cupom: cap+=f"🎟 Cupom {cupom.group(1).upper()}\n"
    cap+=f'\n👉 <a href="{link}">Comprar aqui</a>'
    return cap

def postar(foto,caption):
    token=env().get("TELEGRAM_BOT_TOKEN")
    if token:
        # Telegram recusa a URL da foto do canal-fonte (400 failed to get
        # HTTP URL content) e a postagem caia pra texto puro. Baixar a foto
        # e subir o arquivo direto resolve.
        if foto:
            # Post so texto e defeito: uma falha transitoria ao baixar/subir
            # a foto (urubupromo/45766, 21/12) nao pode derrubar pra texto
            # sem tentar de novo.
            for tentativa in range(2):
                try:
                    req=urllib.request.Request(foto,headers={"User-Agent":"Mozilla/5.0"})
                    with urllib.request.urlopen(req,timeout=30) as r:
                        img=r.read(); ctype=r.headers.get_content_type() or "image/jpeg"
                    if not img: raise ValueError("foto vazia")
                    ext="png" if "png" in ctype else "jpg"
                    boundary="----achadocompensou7MA4YWxkTrZu0gW"
                    parts=[]
                    for nome,valor in [("chat_id",str(CHAT)),("caption",caption),("parse_mode","HTML")]:
                        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{nome}\"\r\n\r\n{valor}\r\n".encode())
                    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"foto.{ext}\"\r\nContent-Type: {ctype}\r\n\r\n".encode())
                    parts.append(img); parts.append(f"\r\n--{boundary}--\r\n".encode())
                    req=urllib.request.Request(f"https://api.telegram.org/bot{token}/sendPhoto",data=b"".join(parts),headers={"Content-Type":f"multipart/form-data; boundary={boundary}"})
                    resp=json.loads(urllib.request.urlopen(req,timeout=60).read())
                    if not resp.get("ok"): raise RuntimeError(f"telegram sendPhoto: {resp}")
                    return {"msg":resp["result"]["message_id"],"foto":True}
                except Exception as e:
                    corpo=""
                    try: corpo=e.read().decode("utf-8","ignore")[:200]
                    except Exception: pass
                    log("erro foto telegram",e,corpo)
                    if tentativa == 0:
                        time.sleep(3)
        data=json.dumps({"chat_id":CHAT,"text":caption,"parse_mode":"HTML"}).encode()
        req=urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",data=data,headers={"Content-Type":"application/json"})
        resp=json.loads(urllib.request.urlopen(req,timeout=30).read())
        if not resp.get("ok"): raise RuntimeError(f"telegram sendMessage: {resp}")
        return {"msg":resp["result"]["message_id"],"foto":False}
    url=env().get("ZAPIER_WEBHOOK_URL")
    if not url:
        log("SEM WEBHOOK, não postou:",caption.splitlines()[2] if len(caption.splitlines())>2 else caption[:60]); return None
    data=json.dumps({"chat_id":CHAT,"photo":foto or "","caption":caption}).encode()
    req=urllib.request.Request(url,data=data,headers={"Content-Type":"application/json"})
    urllib.request.urlopen(req,timeout=30).read(); return {"msg":None,"foto":bool(foto)}

def rodada(dry=False):
    estado=json.loads(ESTADO.read_text()) if ESTADO.exists() else {"vistos":[]}
    vistos=set(estado["vistos"]); novos=0
    postados=estado.get("postados",[]); falhas=estado.get("falhas",{})
    pulados=estado.get("pulados",{})
    for canal in CANAIS:
        try: posts=parse(fetch(canal))
        except Exception as e: log("erro",canal,e); continue
        do_canal=0
        for post in posts:
            # Teto por canal: sem isso as primeiras fontes (quase só ML)
            # enchem os 10 da rodada e Shopee/Amazon/Magalu nunca entram.
            pass # sem limite
            if post["id"] in vistos: continue
            link=link_afiliado(post["links"])
            if not link:
                # Motivo do pulo no estado: sem isso o vigia não distingue
                # fonte lenta de filtro/link quebrando a postagem.
                pulados[post["id"]]="sem_link_afiliado"; continue
            chave=link
            if chave in vistos:
                pulados[post["id"]]="link_repetido"; continue
            vals,pct=preco(post["texto"])
            if not vals:
                pulados[post["id"]]="sem_preco"; continue
            pulados.pop(post["id"],None)
            cap=montar(post,link)
            if dry:
                print("---",post["id"],"\n",cap,"\nfoto:",post["foto"]); continue
            try:
                prova=postar(post["foto"],cap)
            except Exception as e:
                prova=None; log("erro postar",post["id"],e)
            if prova:
                # Só agora é "visto": antes, item que falhava era marcado
                # visto e nunca mais tentava. postados é a prova que o
                # vigia confere (message_id + foto/texto), não o "vistos".
                vistos.add(post["id"]); vistos.add(chave); falhas.pop(post["id"],None)
                postados.append({"fonte":post["id"],"msg":prova["msg"],
                                 "foto":prova["foto"],
                                 "hora":time.strftime("%Y-%m-%d %H:%M:%S")})
                log("postou",post["id"],"msg",prova["msg"],"foto",prova["foto"])
                novos+=1; do_canal+=1
            else:
                falhas[post["id"]]=falhas.get(post["id"],0)+1
                if falhas[post["id"]]>=3:
                    vistos.add(post["id"]); vistos.add(chave)
                    log("desistiu apos 3 falhas",post["id"])
            estado["vistos"]=sorted(vistos)[-3000:]
            estado["postados"]=postados[-500:]; estado["falhas"]=falhas
            estado["pulados"]=dict(list(pulados.items())[-300:])
            ESTADO.write_text(json.dumps(estado))
        pass # sem limite
    estado["vistos"]=sorted(vistos)[-3000:]
    estado["postados"]=postados[-500:]; estado["falhas"]=falhas
    estado["pulados"]=dict(list(pulados.items())[-300:])
    ESTADO.write_text(json.dumps(estado))
    log("rodada fim, postados",novos)

def salvar_estado_github():
    # No GitHub Actions o disco é descartado a cada rodada: sem commitar o
    # estado.json, a próxima rodada reposta os mesmos itens. O checkout já
    # deixa a credencial do GITHUB_TOKEN no git local (contents: write).
    if os.environ.get("GITHUB_ACTIONS") != "true" or not (BASE/".git").exists():
        return
    def git(*args):
        return subprocess.run(["git",*args],cwd=BASE,capture_output=True,text=True)
    git("config","user.name","robo-achadocompensou")
    git("config","user.email","robo@achadocompensou.local")
    git("add","estado.json")
    if git("diff","--cached","--quiet").returncode == 0:
        return
    git("commit","-m","estado do robo")
    r = git("push","origin","HEAD:main")
    if r.returncode != 0:
        git("pull","--rebase","origin","main")
        r = git("push","origin","HEAD:main")
    log("estado salvo no github" if r.returncode == 0 else f"erro ao salvar estado: {r.stderr.strip()[:200]}")

if __name__=="__main__":
    if "--loop" in sys.argv:
        while True:
            h=int(time.strftime("%H"))
            if True:
                try: rodada()
                except Exception as e: log("erro rodada",e)
            time.sleep(300)
    else:
        rodada(dry="--dry" in sys.argv)
        if "--dry" not in sys.argv:
            salvar_estado_github()
