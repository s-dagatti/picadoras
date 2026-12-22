import io
import json
import hashlib
import requests
import base64
from io import StringIO
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, Image, Flowable
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from xml.sax.saxutils import escape
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image as PILImage

# Ícono de la pestaña del navegador (favicon)
icono_pagina = Path("HL 3000.png")
st.set_page_config(
    page_title="Calidad de picado",
    page_icon=str(icono_pagina) if icono_pagina.is_file() else "🚜",
    layout="wide",
)
CULTIVOS = ["Alfalfa", "Ensilado de maíz"]
CONSTIT = ["Almidón", "Proteína bruta", "Fibra detergente neutro", "Fibra detergente ácido", "Azúcar", "Ceniza bruta"]
NUMERICAS = ["Superficie cosechada", "AutoTrac™", "Combustible total", "Peso húmedo total"] + CONSTIT + ["Materia seca", "Largo de corte"]
REQUERIDAS = ["Organizaciones", "Tipo de cultivo", "Primera cosecha", "Último cosechado"] + NUMERICAS[:4]

def numero(x):
    return pd.to_numeric(x.replace({"---": None, "": None, "-": None}), errors="coerce")

class TarjetaKPI(Flowable):
    def __init__(self,items,width=508):
        Flowable.__init__(self);self.items=items;self.width=width;self.height=116
    def draw(self):
        c=self.canv;w=self.width
        c.setFillColor(colors.HexColor('#EFF6F0'));c.setStrokeColor(colors.HexColor('#D0E1D3'))
        c.roundRect(0,0,w,self.height,14,stroke=1,fill=1)
        n=len(self.items);cols=3
        for i,(label,valor) in enumerate(self.items):
            col=i%cols;row=i//cols;x=18+col*(w-30)/cols;y=self.height-31-row*54
            c.setFillColor(colors.HexColor('#65756A'));c.setFont('Helvetica',8)
            c.drawString(x,y,str(label)[:31]);c.setFillColor(colors.HexColor('#205735'));c.setFont('Helvetica-Bold',14)
            c.drawString(x,y-19,str(valor)[:22])

class TablaRedondeada(Flowable):
    def __init__(self,tabla,ancho):
        Flowable.__init__(self);self.tabla=tabla;self.width=ancho;self.height=0
    def wrap(self,availWidth,availHeight):
        _,h=self.tabla.wrap(self.width,availHeight)
        self.height=h+8
        return self.width,self.height
    def draw(self):
        c=self.canv
        c.setFillColor(colors.HexColor('#F7FAF7'))
        c.setStrokeColor(colors.HexColor('#DCE8DE'))
        c.roundRect(0,0,self.width,self.height,9,stroke=1,fill=1)
        c.saveState()
        # Rounded clipping keeps colored table headers inside rounded corners.
        path=c.beginPath();path.roundRect(0,0,self.width,self.height,9)
        c.clipPath(path,stroke=0,fill=0)
        self.tabla.drawOn(c,0,4)
        c.restoreState()

def pdf_reporte(org,inicio,fin,datos,cultivos,minimo,registros,df=None,notas=''):
    verde=colors.HexColor('#245B38');amarillo=colors.HexColor('#E6B839')
    buffer=io.BytesIO();doc=SimpleDocTemplate(buffer,pagesize=(595,842),leftMargin=43,rightMargin=43,topMargin=72,bottomMargin=48)
    sty=getSampleStyleSheet()
    sty.add(ParagraphStyle(name='PicTitle',parent=sty['Title'],fontSize=18,leading=22,textColor=verde,spaceAfter=10))
    sty.add(ParagraphStyle(name='PicH',parent=sty['Heading2'],fontSize=11,leading=14,textColor=verde,spaceBefore=10,spaceAfter=7))
    sty.add(ParagraphStyle(name='PicSmall',parent=sty['Normal'],fontSize=7.5,leading=10))
    sty.add(ParagraphStyle(name='PicCell',parent=sty['Normal'],fontSize=7,leading=9))
    sty.add(ParagraphStyle(name='PicHeadCell',parent=sty['PicCell'],fontName='Helvetica-Bold',textColor=colors.white))
    story=[]
    def para(x,est='PicSmall'):return Paragraph(escape(str(x)),sty[est])
    def h(x):story.append(para(x,'PicH'))
    def tabla(rows,widths,small=False):
        data=[[para(x,'PicHeadCell' if j==0 else 'PicCell') for x in row] for j,row in enumerate(rows)]
        t=Table(data,colWidths=widths,repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),verde),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F1F6F2')]),('TOPPADDING',(0,0),(-1,-1),5 if small else 7),('BOTTOMPADDING',(0,0),(-1,-1),5 if small else 7),('LEFTPADDING',(0,0),(-1,-1),7),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LINEBELOW',(0,0),(-1,0),1,amarillo)]))
        return TablaRedondeada(t,sum(widths))
    def plot_image(fig,width,height,cuadrado=False):
        out=io.BytesIO();fig.savefig(out,format='png',dpi=180,bbox_inches='tight',facecolor='white');plt.close(fig);out.seek(0)
        if cuadrado:
            im=PILImage.open(out).convert('RGB')
            lado=max(im.size)
            lienzo=PILImage.new('RGB',(lado,lado),'white')
            lienzo.paste(im,((lado-im.width)//2,(lado-im.height)//2))
            out=io.BytesIO();lienzo.save(out,format='PNG');out.seek(0)
        return Image(out,width=width,height=height)
    story.append(para('INFORME DE CALIDAD DE PICADO','PicTitle'))
    story.append(para(f'{org}  |  {inicio} al {fin}'))
    story.append(Spacer(1,15));h('Resumen general de campaña')
    story.append(TarjetaKPI(list(datos.items())))
    story.append(Spacer(1,14))
    story.append(para(f'Superficie mínima analizada: {minimo:g} ha  |  Mapas incluidos: {registros}'))
    if df is not None and not df.empty:
        h('Detalle productivo por cultivo')
        rows=[['Cultivo','Hectáreas','Materia verde','AutoTrac']]
        for cultivo,g in df.groupby('Tipo de cultivo'):
            ha=g['Superficie cosechada'].sum()
            hum=pd.to_numeric(g['Peso húmedo total'],errors='coerce').sum() if 'Peso húmedo total' in g else float('nan')
            au=pd.to_numeric(g['AutoTrac™'],errors='coerce').clip(lower=0).fillna(0)
            pct=100*au.clip(upper=g['Superficie cosechada']).sum()/ha if ha else 0
            rows.append([cultivo,f'{ha:,.1f} ha',f'{hum:,.1f} t',f'{pct:.1f} %'])
        story.append(tabla(rows,[166,105,127,110]))
        h('Superficie cosechada por cultivo: evolución mensual')
        hs=df.copy()
        hs['_fecha']=pd.to_datetime(hs['Primera cosecha'],errors='coerce')
        hs=hs.dropna(subset=['_fecha'])
        if not hs.empty:
            hs['_mes']=hs['_fecha'].dt.to_period('M').dt.start_time
            agrupado=hs.groupby(['_mes','Tipo de cultivo'])['Superficie cosechada'].sum().unstack(fill_value=0)
            fig,ax=plt.subplots(figsize=(8.0,3.15))
            eje=np.arange(len(agrupado));base=np.zeros(len(agrupado))
            for nombre,color in [('Ensilado de maíz','#E5B53D'),('Alfalfa','#33865C')]:
                if nombre in agrupado:
                    valores=agrupado[nombre].to_numpy(dtype=float)
                    ax.bar(eje,valores,bottom=base,label=nombre,color=color,width=.62)
                    base+=valores
            ax.set_xticks(eje);ax.set_xticklabels([v.strftime('%m/%Y') for v in agrupado.index],rotation=0,fontsize=8)
            ax.set_ylabel('Hectáreas (ha)');ax.grid(axis='y',alpha=.18)
            ax.set_axisbelow(True);ax.spines[['top','right']].set_visible(False)
            ax.legend(loc='upper center',bbox_to_anchor=(.5,-.16),ncol=2,fontsize=8,frameon=False)
            fig.tight_layout()
            story.append(plot_image(fig,492,194))
        else:story.append(para('No hay fechas válidas para la serie de superficie.'))
        story.append(Spacer(1,16))
        story.append(para('Indicadores calculados sobre los mapas incluidos según los filtros seleccionados. Los promedios de calidad se ponderan por hectáreas con medición.'))
        for cultivo in ['Ensilado de maíz','Alfalfa']:
            d=df[df['Tipo de cultivo'].eq(cultivo)].copy()
            if d.empty:continue
            reglas=({'Materia seca':(25,'intervalo',35,40,32,43),'Almidón':(25,'min',34,None,30,None),'Fibra detergente neutro':(15,'max',36,None,40,None),'Fibra detergente ácido':(15,'max',21,None,24,None),'Proteína bruta':(10,'min',8,None,7,None),'Ceniza bruta':(10,'max',4.5,None,6,None)} if cultivo=='Ensilado de maíz' else {'Materia seca':(25,'intervalo',35,45,30,50),'Proteína bruta':(30,'min',23,None,20,None),'Fibra detergente neutro':(10,'max',40,None,45,None),'Fibra detergente ácido':(15,'max',30,None,35,None),'Ceniza bruta':(20,'max',10,None,12,None)})
            for c in reglas:
                if c not in d:d[c]=np.nan
                d[c]=pd.to_numeric(d[c],errors='coerce')
            def media(g,c):
                m=g[c].notna() & g['Superficie cosechada'].gt(0)
                return float(np.average(g.loc[m,c],weights=g.loc[m,'Superficie cosechada'])) if m.any() else np.nan
            def estado(v,r):
                if pd.isna(v):return np.nan
                _,tipo,a,b,c,e=r
                if tipo=='intervalo':return 1 if a<=v<=b else (.7 if c<=v<=e else .3)
                if tipo=='min':return 1 if v>a else (.7 if v>=c else .3)
                return 1 if v<a else (.7 if v<=c else .3)
            story.append(PageBreak());story.append(para('CALIDAD DE '+cultivo.upper(),'PicTitle'))
            h('Evolución histórica de componentes')
            fecha=pd.to_datetime(d['Primera cosecha'],errors='coerce');hist=d.assign(_fecha=fecha).dropna(subset=['_fecha']).copy()
            if not hist.empty:
                hist['_periodo']=hist['_fecha'].dt.to_period('M').dt.start_time
                fig,ax=plt.subplots(figsize=(8.0,2.4))
                colores=['#286344','#e5aa32','#3a82a3','#8d6cab','#a15c4c','#77935d']
                for i,c in enumerate(reglas):
                    puntos=[(f,media(g,c)) for f,g in hist.groupby('_periodo')]
                    puntos=[(f,v) for f,v in puntos if pd.notna(v)]
                    if puntos:ax.plot([f for f,v in puntos],[v for f,v in puntos],marker='o',markersize=3,label=c,color=colores[i])
                ax.set_ylabel('%');ax.grid(alpha=.16);ax.tick_params(labelsize=7)
                ax.legend(loc='upper center',bbox_to_anchor=(.5,-.16),ncol=3,fontsize=6,frameon=False)
                fig.tight_layout();story.append(plot_image(fig,492,148))
            else:story.append(para('No hay fechas válidas para la serie histórica.'))
            h('Objetivos de calidad y promedio del cliente')
            nombres=list(reglas);vals=[media(d,c) for c in nombres]
            techo=max(60,float(np.ceil(max([v for v in vals if pd.notna(v)]+[50])/10)*10))
            lo=[];hi=[];objetivos=[]
            for c,r in reglas.items():
                _,tipo,a,b,_,_=r
                if tipo=='intervalo':lo.append(a);hi.append(b);objetivos.append(f'{a}-{b}%')
                elif tipo=='min':lo.append(a);hi.append(techo);objetivos.append(f'>{a}%')
                else:lo.append(0);hi.append(a);objetivos.append(f'<{a}%')
            angles=np.linspace(0,2*np.pi,len(nombres),endpoint=False)
            angles=np.r_[angles,angles[0]]
            fig=plt.figure(figsize=(5.2,5.2));ax=fig.add_subplot(111,polar=True)
            ax.set_aspect('equal', adjustable='box')
            ax.set_theta_offset(np.pi/2);ax.set_theta_direction(-1)
            ax.fill_between(angles,np.r_[lo,lo[0]],np.r_[hi,hi[0]],color='#3d9963',alpha=.24,label='Rango objetivo')
            ax.plot(angles,np.r_[lo,lo[0]],color='#33865c',linewidth=.9)
            ax.plot(angles,np.r_[hi,hi[0]],color='#33865c',linewidth=.9)
            actual=np.array([float(v) if pd.notna(v) else np.nan for v in vals]);ax.plot(angles,np.r_[actual,actual[0]],color='#d59b24',linewidth=2,linestyle='--',marker='o',markersize=3,label='Promedio actual')
            ax.set_xticks(angles[:-1]);ax.set_xticklabels([{'Fibra detergente neutro':'FDN','Fibra detergente ácido':'FDA','Proteína bruta':'Proteína','Ceniza bruta':'Cenizas'}.get(n,n) for n in nombres],fontsize=7)
            ax.set_ylim(0,techo);ax.tick_params(axis='y',labelsize=6);ax.grid(alpha=.18)
            fig.legend(loc='lower center',ncol=2,fontsize=7,frameon=False,bbox_to_anchor=(.5,.01));fig.subplots_adjust(left=.14,right=.86,top=.87,bottom=.15)
            imagen=plot_image(fig,248,248,cuadrado=True)
            objetivos_tabla=tabla([['Componente','Objetivo','Actual']]+[[{'Fibra detergente neutro':'FDN','Fibra detergente ácido':'FDA','Proteína bruta':'Proteína','Ceniza bruta':'Cenizas'}.get(n,n),objetivos[i],f'{vals[i]:.1f}%' if pd.notna(vals[i]) else '-'] for i,n in enumerate(nombres)],[93,64,65],small=True)
            bloque=Table([[imagen,objetivos_tabla]],colWidths=[270,238]);bloque.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),4)]));story.append(bloque)
            story.append(para('Zona verde: rangos objetivo. Línea punteada: promedios reales (%). Los límites abiertos se extienden hasta el extremo del eje.'))
            pesos=[]
            for _,row in d.iterrows():
                validos=[(estado(row[c],r),r[0]) for c,r in reglas.items()]
                validos=[(v,w) for v,w in validos if pd.notna(v)]
                pesos.append(100*sum(v*w for v,w in validos)/sum(w for _,w in validos) if validos else np.nan)
            d['Score calidad']=pesos
            def ranking(col,limit=None):
                if col not in d:return []
                result=[]
                for nombre,g in d.groupby(col,dropna=True):
                    score=media(g,'Score calidad')
                    if pd.notna(score):result.append((str(nombre),float(g['Superficie cosechada'].sum()),score))
                result.sort(key=lambda x:(-x[2],-x[1]));return result[:limit] if limit else result
            maquinas=ranking('Nombre de máquina' if 'Nombre de máquina' in d else 'Equipo')
            clientes=ranking('Clientes',10)
            story.append(PageBreak());story.append(para('RANKINGS DE '+cultivo.upper(),'PicTitle'))
            story.append(para('Ordenados por score de calidad, ponderado por hectáreas con datos.'))
            def compact(titulo,datos):
                filas=[[titulo,'Ha','Score']]+[[n,f'{ha:,.1f}',f'{sc:.1f}'] for n,ha,sc in datos]
                return tabla(filas,[145,53,50],small=True)
            doble=Table([[compact('Maquinaria',maquinas),compact('Top 10 clientes',clientes)]],colWidths=[254,254]);doble.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),6)]));story.append(Spacer(1,15));story.append(doble)
            h('Top 3 de lotes por calidad de forraje')
            campos=[c for c in ['Clientes','Granjas','Campos'] if c in d.columns]
            if campos:
                top=[]
                for clave,g in d.groupby(campos,dropna=False):
                    score=media(g,'Score calidad')
                    if pd.isna(score):continue
                    clave=clave if isinstance(clave,tuple) else (clave,)
                    # La clave de campo incluye cliente y granja para no mezclar lotes homónimos.
                    nombre=' / '.join(str(x) for x in clave if pd.notna(x))
                    valores=[media(g,c) for c in reglas]
                    top.append((nombre,g['Superficie cosechada'].sum(),score,valores))
                top.sort(key=lambda x:(-x[2],-x[1]))
                top=top[:3]
                if top:
                    abrevia={'Materia seca':'MS','Almidón':'Almidón','Proteína bruta':'PB','Fibra detergente neutro':'FDN','Fibra detergente ácido':'FDA','Ceniza bruta':'Cenizas'}
                    etiquetas=[abrevia[c] for c in reglas]
                    cab=['Lote','Sup. (ha)','Score']+etiquetas
                    ancho_lote=127 if len(etiquetas)==6 else 153
                    resto=(508-ancho_lote-59-45)/len(etiquetas)
                    widths=[ancho_lote,59,45]+[resto]*len(etiquetas)
                    filas=[cab]
                    for nombre,ha,score,vals in top:
                        filas.append([nombre,f'{ha:,.1f}',f'{score:.1f}']+[f'{v:.1f}%' if pd.notna(v) else '-' for v in vals])
                    # Compacto, con encabezados abreviados y celdas que ajustan el texto.
                    story.append(tabla(filas,widths,small=True))
                else:story.append(para('No hay lotes con parámetros de calidad medidos.'))
            else:story.append(para('No hay identificadores de lote en el archivo.'))
            def marco(canvas, document):
                canvas.saveState()
                w, h = document.pagesize
        
                # Línea amarilla del encabezado
                canvas.setStrokeColor(amarillo)
                canvas.setLineWidth(2)
                canvas.line(43, h-61, w-43, h-61)
        
                # Logos
                for nombre, x in [
                    ('isg.png', 43),
                    ('john-deere-logo.png', w-127)
                ]:
                    path = Path(nombre)
        
                    if path.exists():
                        try:
                            from reportlab.lib.utils import ImageReader
        
                            iw, ih = ImageReader(str(path)).getSize()
                            cw = 83
                            ch = min(36, cw * ih / iw)
        
                            # Posición vertical independiente
                            if nombre == 'john-deere-logo.png':
                                y = h - 38  # John Deere: 10 puntos más arriba
                            else:
                                y = h - 48  # ISG: posición original
        
                            canvas.drawImage(
                                str(path),
                                x,
                                y,
                                width=cw,
                                height=ch,
                                preserveAspectRatio=True,
                                mask='auto'
                            )
        
                        except Exception:
                            pass
        
                # Pie de página
                canvas.setFillColor(verde)
                canvas.setFont('Helvetica', 8)
        
                canvas.drawString(
                    43, 27,
                    'Informe técnico | Calidad de picado'
                )
        
                canvas.drawRightString(
                    w-43, 27,
                    f'Página {document.page}'
                )
        
                canvas.restoreState()
        
            doc.build(
                story,
                onFirstPage=marco,
                onLaterPages=marco
            )
        
            return buffer.getvalue()

        # Pie de página
        canvas.setFillColor(verde)
        canvas.setFont('Helvetica', 8)

        canvas.drawString(
            43, 27,
            'Informe técnico | Calidad de picado'
        )

        canvas.drawRightString(
            w-43, 27,
            f'Página {document.page}'
        )

        canvas.restoreState()

    doc.build(
        story,
        onFirstPage=marco,
        onLaterPages=marco
    )

    return buffer.getvalue()

# Mismo repositorio y esquema de seguimiento que cierre de campaña.
REPO_OWNER = "suyai-d"
REPO_NAME = "reportes-seguridad-db"
BRANCH = "main"

def github_headers():
    token = st.secrets.get("GITHUB_TOKEN", "")
    if not token:
        raise RuntimeError("Falta GITHUB_TOKEN en los secrets de Streamlit.")
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

def leer_github(nombre):
    url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/contents/{nombre}"
    r = requests.get(url, headers=github_headers(), params={"ref": BRANCH}, timeout=12)
    r.raise_for_status()
    item = r.json()
    return base64.b64decode(item["content"]).decode("utf-8-sig"), item["sha"], url

def verificar_usuario(usuario):
    contenido, _, _ = leer_github("usuarios_permitidos.csv")
    usuarios = pd.read_csv(StringIO(contenido))
    if "usuarios" not in usuarios.columns:
        raise RuntimeError("Falta la columna usuarios en usuarios_permitidos.csv")
    permitidos = usuarios["usuarios"].astype(str).str.strip().str.upper()
    return usuario.strip().upper() in set(permitidos)

def registrar_evento_github(usuario, accion, cliente="N/A"):
    # Reintenta con el SHA nuevo si hubo escritura simultánea.
    for intento in range(3):
        contenido, sha, url = leer_github("registro_actividad.csv")
        tabla = pd.read_csv(StringIO(contenido))
        fila = {"fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "usuario": usuario.strip().upper(), "accion": accion, "cliente": cliente}
        tabla = pd.concat([tabla, pd.DataFrame([fila])], ignore_index=True)
        datos = base64.b64encode(tabla.to_csv(index=False).encode("utf-8")).decode("ascii")
        r = requests.put(url, headers=github_headers(), json={"message": f"Log picado: {accion}", "content": datos, "sha": sha, "branch": BRANCH}, timeout=15)
        if r.status_code in (200, 201):
            return True
        if r.status_code not in (409, 422):
            r.raise_for_status()
    raise RuntimeError("Conflicto al actualizar registro_actividad.csv. Volvé a intentar.")

if "picado_autenticado" not in st.session_state:
    st.session_state.picado_autenticado = False
if not st.session_state.picado_autenticado:
    st.title("Acceso al informe de calidad de picado")
    legajo = st.text_input("Ingresá tu legajo", placeholder="X000000")
    if st.button("Ingresar al tablero", type="primary"):
        try:
            if not verificar_usuario(legajo):
                st.error("Usuario no autorizado.")
            else:
                registrar_evento_github(legajo, "Ingreso al Informe Calidad de Picado")
                st.session_state.picado_usuario = legajo.strip().upper()
                st.session_state.picado_autenticado = True
                st.rerun()
        except Exception as error:
            st.error(f"No se pudo validar o registrar el ingreso: {error}")
    st.stop()

# Encabezado de la aplicación con el logo de la picadora
logo_picadora = Path("Picadora.png")
if logo_picadora.is_file():
    col_logo, col_titulo = st.columns([1, 12], vertical_alignment="center")
    with col_logo:
        st.image(str(logo_picadora), use_container_width=True)
    with col_titulo:
        st.title("Informe de calidad de picado")
else:
    st.title("🚜 Informe de calidad de picado")
st.caption('Alfalfa y ensilado de maíz | Reporte para clientes')
with st.sidebar:
    asesor = st.session_state.picado_usuario
    st.success(f'Usuario: {asesor}')
    st.header('Carga')
    archivo = st.file_uploader('Excel de picado', type=['xlsx'])
if not asesor.strip():
    st.info('Ingresá tu usuario X para continuar.')
    st.stop()
if archivo is None:
    st.info('Cargá el Excel para comenzar.')
    st.stop()
try:
    df = pd.read_excel(archivo, engine='openpyxl')
except Exception as e:
    st.error(f'No se pudo leer el Excel: {e}')
    st.stop()
df.columns = df.columns.astype(str).str.strip()
faltantes = [c for c in REQUERIDAS if c not in df.columns]
if faltantes:
    st.error('Faltan columnas: ' + ', '.join(faltantes))
    st.stop()
for c in NUMERICAS:
    if c not in df.columns: df[c] = pd.NA
    df[c] = numero(df[c])
for c in ['Primera cosecha','Último cosechado']:
    df[c] = pd.to_datetime(df[c], errors='coerce', format='mixed')
df['Tipo de cultivo'] = df['Tipo de cultivo'].astype(str).str.strip()
df['Organizaciones'] = df['Organizaciones'].astype(str).str.strip()
with st.sidebar:
    st.header('Filtros')
    organizaciones = sorted(df['Organizaciones'].dropna().unique().tolist())
    org = st.selectbox('Organización para el informe', organizaciones)
    minimo = st.number_input('Superficie mínima (ha)', min_value=0.0, value=2.0, step=0.5)
    cultivos = st.multiselect('Cultivos incluidos', CULTIVOS, default=CULTIVOS)
    st.caption('El PDF incluye solamente los registros que cumplen todos los filtros.')
filtrado = df[(df['Organizaciones'] == org) & (df['Tipo de cultivo'].isin(cultivos)) & (df['Superficie cosechada'] >= minimo)].copy()
if filtrado.empty:
    st.warning('No hay registros con estos filtros. Revisá organización, cultivos y superficie mínima.')
    st.stop()
inicio_dt = filtrado['Primera cosecha'].min()
fin_dt = filtrado['Último cosechado'].max()
inicio = inicio_dt.strftime('%d/%m/%Y') if pd.notna(inicio_dt) else 'Sin fecha'
fin = fin_dt.strftime('%d/%m/%Y') if pd.notna(fin_dt) else 'Sin fecha'
ha = filtrado['Superficie cosechada'].sum()
auto = filtrado['AutoTrac™'].clip(lower=0).fillna(0)
auto = auto.where(auto <= filtrado['Superficie cosechada'], filtrado['Superficie cosechada'])
porc_auto = auto.sum()/ha*100 if ha else 0
litros = filtrado['Combustible total'].sum(min_count=1)
comb = litros/ha if ha and pd.notna(litros) else None
mask = filtrado[CONSTIT].notna().any(axis=1)
ha_const = filtrado.loc[mask, 'Superficie cosechada'].sum()
t_humedas = filtrado['Peso húmedo total'].sum(min_count=1)
fmt = lambda n, d=1: f'{n:,.{d}f}'.replace(',', 'X').replace('.', ',').replace('X','.') if pd.notna(n) else 'N/D'
indicadores = {'Hectáreas picadas': f'{fmt(ha)} ha', 'Uso de AutoTrac': f'{fmt(porc_auto)} %', 'Consumo promedio': f'{fmt(comb)} L/ha', 'Hectáreas con constituyentes': f'{fmt(ha_const)} ha ({fmt(ha_const/ha*100 if ha else 0)} %)', 'Producción húmeda': f'{fmt(t_humedas)} t'}
st.subheader(org)
st.write(f'**Período analizado:** {inicio} al {fin} · **Registros incluidos:** {len(filtrado)}')
cols = st.columns(5)
for col,(nombre,valor) in zip(cols,indicadores.items()): col.metric(nombre,valor)
st.divider()
st.subheader('Distribución por cultivo')
resumen = filtrado.groupby('Tipo de cultivo', as_index=False).agg(**{'Hectáreas':('Superficie cosechada','sum'),'Producción húmeda (t)':('Peso húmedo total','sum'),'Combustible (L)':('Combustible total','sum')})
st.dataframe(resumen, hide_index=True, use_container_width=True)
# ===== Evolución de superficie y adopción de AutoTrac =====
st.divider()
st.header('Evolución de hectáreas picadas')
periodicidad = st.radio('Agrupación temporal', ['Semanal', 'Mensual'], horizontal=True)
hist = filtrado.dropna(subset=['Primera cosecha']).copy()
if not hist.empty:
    hist['Período'] = (hist['Primera cosecha'].dt.to_period('W').dt.start_time if periodicidad == 'Semanal' else hist['Primera cosecha'].dt.to_period('M').dt.start_time)
    serie_ha = hist.groupby(['Período', 'Tipo de cultivo'], as_index=False)['Superficie cosechada'].sum()
    fig = px.bar(serie_ha, x='Período', y='Superficie cosechada', color='Tipo de cultivo', barmode='stack', labels={'Superficie cosechada':'Hectáreas (ha)'}, color_discrete_map={'Ensilado de maíz':'#e8b83b','Alfalfa':'#33865c'})
    fig.update_layout(legend_title_text='Cultivo', hovermode='x unified')
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info('No hay fechas válidas para la serie histórica.')
ha_cultivo = filtrado.groupby('Tipo de cultivo')['Superficie cosechada'].sum()
c1,c2=st.columns(2)
c1.metric('🌽 Hectáreas de ensilado de maíz', f"{fmt(ha_cultivo.get('Ensilado de maíz',0))} ha")
c2.metric('🌱 Hectáreas de alfalfa', f"{fmt(ha_cultivo.get('Alfalfa',0))} ha")

st.subheader('Uso de AutoTrac por máquina y cultivo')
maquina_col = 'Nombre de máquina' if 'Nombre de máquina' in filtrado.columns else ('Equipo' if 'Equipo' in filtrado.columns else None)
if maquina_col:
    maqs = filtrado.copy()
    maqs[maquina_col] = maqs[maquina_col].fillna('Sin identificar').astype(str)
    maqs['Ha AutoTrac'] = maqs['AutoTrac™'].clip(lower=0).fillna(0).clip(upper=maqs['Superficie cosechada'])
    tabla_auto = maqs.groupby([maquina_col,'Tipo de cultivo'],as_index=False).agg(**{'Hectáreas':('Superficie cosechada','sum'),'Ha AutoTrac':('Ha AutoTrac','sum'),'Mapas':('Superficie cosechada','size')})
    tabla_auto['AutoTrac (%)'] = np.where(tabla_auto['Hectáreas']>0,100*tabla_auto['Ha AutoTrac']/tabla_auto['Hectáreas'],0)
    st.dataframe(tabla_auto.rename(columns={maquina_col:'Máquina'}).round(2),hide_index=True,use_container_width=True)
else:
    st.info('El Excel no incluye una columna de máquina.')

# ===== Calidad de ensilado de maíz =====
st.divider()
st.header('Calidad por cultivo')
def estado_calidad(valor, regla):
    if pd.isna(valor): return np.nan
    _,tipo,a,b,c,d=regla
    if tipo=='intervalo':
        return 1.0 if a<=valor<=b else (0.7 if c<=valor<=d else 0.3)
    if tipo=='min': return 1.0 if valor>a else (0.7 if valor>=c else 0.3)
    return 1.0 if valor<a else (0.7 if valor<=c else 0.3)
def media_ponderada(grupo, columna):
    valido=grupo[columna].notna() & grupo['Superficie cosechada'].gt(0)
    return np.average(grupo.loc[valido,columna],weights=grupo.loc[valido,'Superficie cosechada']) if valido.any() else np.nan
def radar_rangos(parametros, valores, titulo):
    """Bandas objetivo reales, en %; límites abiertos se extienden hasta el eje."""
    nombres=list(parametros)
    # Un eje común en porcentaje evita confundir cumplimiento con valores medidos.
    max_observado=max([float(v) for v in valores if pd.notna(v)]+[50.0])
    techo=max(60.0, float(np.ceil(max_observado/10)*10))
    minimos=[]; maximos=[]
    for nombre in nombres:
        _,tipo,a,b,_,_=parametros[nombre]
        if tipo=='intervalo': bajo,alto=a,b
        elif tipo=='min': bajo,alto=a,techo
        else: bajo,alto=0,a
        minimos.append(float(bajo)); maximos.append(float(alto))
    # Banda entre los dos contornos: NO es un polígono desde cero.
    grafico=go.Figure()
    grafico.add_trace(go.Scatterpolar(r=minimos+[minimos[0]],theta=nombres+[nombres[0]],mode='lines',line=dict(color='#33865c',width=1),name='Límite inferior'))
    grafico.add_trace(go.Scatterpolar(r=maximos+[maximos[0]],theta=nombres+[nombres[0]],mode='lines',fill='tonext',fillcolor='rgba(51,134,92,0.24)',line=dict(color='#33865c',width=2),name='Rango objetivo'))
    actuales=[float(v) if pd.notna(v) else None for v in valores]
    grafico.add_trace(go.Scatterpolar(r=actuales+[actuales[0]],theta=nombres+[nombres[0]],mode='lines+markers',line=dict(color='#e3a52d',dash='dash',width=3),marker=dict(size=7),name='Promedio del cliente',connectgaps=False))
    grafico.update_layout(title=titulo,polar=dict(radialaxis=dict(range=[0,techo],ticksuffix=' %',visible=True)),height=490,legend=dict(orientation='h',y=-0.12),margin=dict(t=65,b=80))
    return grafico

tab_maiz, tab_alfalfa = st.tabs(['🌽 Ensilado de maíz', '🌱 Alfalfa'])
with tab_maiz:
    st.header('Calidad de forraje: ensilado de maíz')
    maiz = filtrado[filtrado['Tipo de cultivo'].eq('Ensilado de maíz')].copy()
    PARAMS = {'Materia seca':(25, 'intervalo',35,40,32,43),
              'Almidón':(25,'min',34,None,30,None),
              'Fibra detergente neutro':(15,'max',36,None,40,None),
              'Fibra detergente ácido':(15,'max',21,None,24,None),
              'Proteína bruta':(10,'min',8,None,7,None),
              'Ceniza bruta':(10,'max',4.5,None,6,None)}
    if maiz.empty:
        st.info('No hay registros de ensilado de maíz con los filtros actuales.')
    else:
        for campo in PARAMS:
            if campo not in maiz.columns: maiz[campo]=np.nan
            maiz[campo]=pd.to_numeric(maiz[campo],errors='coerce')
            maiz['_p_'+campo] = maiz[campo].map(lambda v: estado_calidad(v,PARAMS[campo]))
        puntajes=[('_p_'+k,w) for k,(w,*_) in PARAMS.items()]
        numerador=sum(maiz[k].fillna(0)*w for k,w in puntajes)
        denominador=sum(maiz[k].notna()*w for k,w in puntajes)
        maiz['Score calidad'] = (100*numerador/denominador.replace(0,np.nan)).round(1)
        maiz['Nivel'] = np.select([maiz['Score calidad']>=75,maiz['Score calidad']>=55],['Alta','Moderada'],default='Crítica')
        maiz.loc[maiz['Score calidad'].isna(),'Nivel']='Sin datos'
        st.caption('Promedios y rankings ponderados por hectáreas con medición. El score considera solo parámetros disponibles: MS 25%, almidón 25%, FDN 15%, FDA 15%, proteína 10% y cenizas 10%. Rangos orientativos configurables en el código, no una evaluación de laboratorio certificada.')
        trio=st.columns(3)
        for col,campo in zip(trio,['Materia seca','Almidón','Proteína bruta']):
            val=media_ponderada(maiz,campo)
            col.metric(campo, f'{val:.1f} %' if pd.notna(val) else 'Sin datos')
        st.subheader('Evolución de materia seca, almidón y proteína')
        calidad_hist=maiz.dropna(subset=['Primera cosecha']).copy()
        if not calidad_hist.empty:
            calidad_hist['Período']=(calidad_hist['Primera cosecha'].dt.to_period('W').dt.start_time if periodicidad=='Semanal' else calidad_hist['Primera cosecha'].dt.to_period('M').dt.start_time)
            puntos=[]
            for fecha,g in calidad_hist.groupby('Período'):
                for parametro in ['Materia seca','Almidón','Proteína bruta']:
                    puntos.append({'Período':fecha,'Parámetro':parametro,'Promedio (%)':media_ponderada(g,parametro)})
            fig=px.line(pd.DataFrame(puntos),x='Período',y='Promedio (%)',color='Parámetro',markers=True)
            st.plotly_chart(fig,use_container_width=True)
        st.subheader('Resumen de calidad de forraje y rangos objetivo')
        etiquetas=list(PARAMS)
        valores=[media_ponderada(maiz,k) for k in etiquetas]
        metas=['35–40 %','>34 %','<36 %','<21 %','>8 %','<4,5 %']
        radar=radar_rangos(PARAMS,valores,'Maíz: rango objetivo y promedio real')
        izquierda,derecha=st.columns([2,1])
        with izquierda: st.plotly_chart(radar,use_container_width=True)
        with derecha:
            st.markdown('**Valores medidos y objetivos**')
            st.dataframe(pd.DataFrame({'Parámetro':etiquetas,'Promedio (%)':[round(v,2) if pd.notna(v) else None for v in valores],'Objetivo':metas}),hide_index=True,use_container_width=True)
        st.caption('El área verde muestra los intervalos objetivo reales en porcentaje. En objetivos de un solo límite, la banda se extiende hasta 0 % o el máximo del eje; la línea punteada representa los promedios medidos.')
        st.subheader('Relación entre materia seca y almidón')
        disp=maiz.dropna(subset=['Materia seca','Almidón'])
        if not disp.empty:
            hover=[c for c in ['Clientes','Campos',maquina_col] if c and c in disp.columns]
            fig=px.scatter(disp,x='Materia seca',y='Almidón',size='Superficie cosechada',color='Score calidad',hover_data=hover,color_continuous_scale='RdYlGn',labels={'Materia seca':'Materia seca (%)','Almidón':'Almidón (%)'})
            fig.add_vrect(x0=35,x1=40,fillcolor='green',opacity=.08,line_width=0)
            fig.add_hline(y=34,line_dash='dash',line_color='green')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('Sin pares de materia seca y almidón medidos.')
        def ranking(grupo_col):
            if not grupo_col or grupo_col not in maiz.columns: return pd.DataFrame()
            filas=[]
            for nombre,g in maiz.groupby(grupo_col,dropna=True):
                val=media_ponderada(g,'Score calidad')
                filas.append({'Nombre':nombre,'Hectáreas':g['Superficie cosechada'].sum(),'Score calidad':val,'Mapas':len(g)})
            return (pd.DataFrame(filas).dropna(subset=['Score calidad']).sort_values(['Score calidad','Hectáreas'],ascending=[False,False]).round(2) if filas else pd.DataFrame(columns=['Nombre','Hectáreas','Score calidad','Mapas']))
        a,b=st.columns(2)
        with a:
            st.subheader('Ranking de equipos')
            st.dataframe(ranking(maquina_col),hide_index=True,use_container_width=True)
        with b:
            st.subheader('Ranking de clientes')
            st.dataframe(ranking('Clientes'),hide_index=True,use_container_width=True)
        st.subheader('Ranking de campos por calidad de forraje')
        claves=[c for c in ['Clientes','Granjas','Campos'] if c in maiz.columns]
        if claves:
            filas=[]
            for nombre,g in maiz.groupby(claves,dropna=False):
                nombre=nombre if isinstance(nombre,tuple) else (nombre,)
                fila=dict(zip(claves,nombre))
                fila['Hectáreas']=g['Superficie cosechada'].sum()
                for c in ['Score calidad']+list(PARAMS)+(['Largo de corte'] if 'Largo de corte' in g else []): fila[c]=media_ponderada(g,c)
                filas.append(fila)
            tabla_campos=pd.DataFrame(filas).dropna(subset=['Score calidad']).sort_values('Score calidad',ascending=False)
            st.dataframe(tabla_campos.round(2),hide_index=True,use_container_width=True)
        else: st.info('No se encontraron identificadores de campos.')

with tab_alfalfa:
    st.header('Calidad de forraje: alfalfa')
    alfalfa=filtrado[filtrado['Tipo de cultivo'].eq('Alfalfa')].copy()
    PARAMS_ALF={'Materia seca':(25,'intervalo',35,45,30,50),
                'Proteína bruta':(30,'min',23,None,20,None),
                'Fibra detergente neutro':(10,'max',40,None,45,None),
                'Fibra detergente ácido':(15,'max',30,None,35,None),
                'Ceniza bruta':(20,'max',10,None,12,None)}
    if alfalfa.empty:
        st.info('No hay registros de alfalfa con los filtros actuales.')
    else:
        for campo in PARAMS_ALF:
            if campo not in alfalfa.columns: alfalfa[campo]=np.nan
            alfalfa[campo]=pd.to_numeric(alfalfa[campo],errors='coerce')
            alfalfa['_p_'+campo]=alfalfa[campo].map(lambda v:estado_calidad(v,PARAMS_ALF[campo]))
        pesos=[('_p_'+k,v[0]) for k,v in PARAMS_ALF.items()]
        num=sum(alfalfa[c].fillna(0)*peso for c,peso in pesos)
        den=sum(alfalfa[c].notna()*peso for c,peso in pesos)
        alfalfa['Score calidad']=(100*num/den.replace(0,np.nan)).round(1)
        st.caption('Score de alfalfa: MS 25%, proteína 30%, FDN 10%, FDA 15%, cenizas 20%. Los parámetros faltantes no se penalizan; promedios ponderados por hectáreas. Objetivos tomados del tablero de referencia.')
        kpis=st.columns(5)
        for col,campo in zip(kpis,PARAMS_ALF):
            val=media_ponderada(alfalfa,campo)
            col.metric(campo, f'{val:.1f} %' if pd.notna(val) else 'Sin datos')
        st.subheader('Evolución histórica de calidad de alfalfa')
        ah=alfalfa.dropna(subset=['Primera cosecha']).copy()
        if not ah.empty:
            ah['Período']=(ah['Primera cosecha'].dt.to_period('W').dt.start_time if periodicidad=='Semanal' else ah['Primera cosecha'].dt.to_period('M').dt.start_time)
            pts=[{'Período':fecha,'Parámetro':campo,'Promedio (%)':media_ponderada(g,campo)} for fecha,g in ah.groupby('Período') for campo in PARAMS_ALF]
            st.plotly_chart(px.line(pd.DataFrame(pts),x='Período',y='Promedio (%)',color='Parámetro',markers=True),use_container_width=True)
        st.subheader('Radar de calidad de alfalfa')
        et=list(PARAMS_ALF); vals=[media_ponderada(alfalfa,k) for k in et]
        fig=radar_rangos(PARAMS_ALF,vals,'Alfalfa: rango objetivo y promedio real')
        iz,de=st.columns([2,1])
        with iz: st.plotly_chart(fig,use_container_width=True)
        with de:
            st.dataframe(pd.DataFrame({'Parámetro':et,'Promedio (%)':[round(v,2) if pd.notna(v) else None for v in vals],'Objetivo':['35–45 %','>23 %','<40 %','<30 %','<10 %']}),hide_index=True,use_container_width=True)
        st.caption('Radar en porcentaje real. El área verde es la banda objetivo entre límites; la línea amarilla punteada es el promedio medido. Los límites abiertos se extienden hasta 0 % o el máximo del eje.')
        st.subheader('Relación proteína y FDN')
        scatter=alfalfa.dropna(subset=['Proteína bruta','Fibra detergente neutro'])
        if not scatter.empty:
            fig=px.scatter(scatter,x='Proteína bruta',y='Fibra detergente neutro',size='Superficie cosechada',color='Score calidad',color_continuous_scale='RdYlGn',hover_data=[c for c in ['Clientes','Campos'] if c in scatter.columns])
            fig.add_vline(x=23,line_dash='dash',line_color='green'); fig.add_hline(y=40,line_dash='dash',line_color='green')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('No hay mediciones simultáneas de proteína y FDN.')
        def ranking_alf(col):
            if not col or col not in alfalfa.columns:return pd.DataFrame()
            filas=[]
            for nombre,g in alfalfa.groupby(col,dropna=True):
                filas.append({'Nombre':nombre,'Hectáreas':g['Superficie cosechada'].sum(),'Score calidad':media_ponderada(g,'Score calidad'),'Mapas':len(g)})
            if not filas:return pd.DataFrame(columns=['Nombre','Hectáreas','Score calidad','Mapas'])
            return pd.DataFrame(filas).dropna(subset=['Score calidad']).sort_values(['Score calidad','Hectáreas'],ascending=False).round(2)
        iz,de=st.columns(2)
        with iz:
            st.subheader('Ranking de equipos')
            st.dataframe(ranking_alf(maquina_col),hide_index=True,use_container_width=True)
        with de:
            st.subheader('Ranking de clientes')
            st.dataframe(ranking_alf('Clientes'),hide_index=True,use_container_width=True)
        st.subheader('Ranking de campos de alfalfa')
        claves=[c for c in ['Clientes','Granjas','Campos'] if c in alfalfa.columns]
        if claves:
            filas=[]
            for nombre,g in alfalfa.groupby(claves,dropna=False):
                nom=nombre if isinstance(nombre,tuple) else (nombre,)
                fila=dict(zip(claves,nom)); fila['Hectáreas']=g['Superficie cosechada'].sum()
                for c in ['Score calidad']+list(PARAMS_ALF)+(['Largo de corte'] if 'Largo de corte' in g else []):fila[c]=media_ponderada(g,c)
                filas.append(fila)
            if filas:
                st.dataframe(pd.DataFrame(filas).dropna(subset=['Score calidad']).sort_values('Score calidad',ascending=False).round(2),hide_index=True,use_container_width=True)

st.subheader('Registros incluidos')
st.dataframe(filtrado[[c for c in ['Clientes','Granjas','Campos','Tipo de cultivo','Superficie cosechada','AutoTrac™','Peso húmedo total'] if c in filtrado.columns]], hide_index=True, use_container_width=True)
reporte = pdf_reporte(org, inicio, fin, indicadores, cultivos, minimo, len(filtrado), filtrado)
st.divider()
st.subheader('Generación del informe')
def registrar_descarga_picado(cliente):
    try:
        registrar_evento_github(st.session_state.picado_usuario, "Exportó Reporte Calidad de Picado a PDF", cliente)
        st.session_state.picado_log_resultado = "✅ Descarga registrada en el tablero de seguimiento."
    except Exception as error:
        st.session_state.picado_log_resultado = f"⚠️ PDF disponible, pero no se pudo registrar la descarga: {error}"

if st.session_state.get("picado_log_resultado"):
    st.info(st.session_state.pop("picado_log_resultado"))
st.download_button('📄 Descargar informe PDF', reporte,
    file_name='calidad_picado_'+''.join(ch if ch.isalnum() else '_' for ch in org)+'.pdf',
    mime='application/pdf', type='primary', on_click=registrar_descarga_picado, args=(org,))
st.caption('El clic de descarga se registra en el mismo registro_actividad.csv del cierre de campaña. No implica que el PDF haya sido entregado al cliente.')
