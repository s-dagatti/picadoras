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
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.enums import TA_CENTER

st.set_page_config(page_title="Calidad de picado", layout="wide")
CULTIVOS = ["Alfalfa", "Ensilado de maíz"]
CONSTIT = ["Almidón", "Proteína bruta", "Fibra detergente neutro", "Fibra detergente ácido", "Azúcar", "Ceniza bruta"]
NUMERICAS = ["Superficie cosechada", "AutoTrac™", "Combustible total", "Peso húmedo total"] + CONSTIT
REQUERIDAS = ["Organizaciones", "Tipo de cultivo", "Primera cosecha", "Último cosechado"] + NUMERICAS[:4]

def numero(x):
    return pd.to_numeric(x.replace({"---": None, "": None, "-": None}), errors="coerce")

def pdf_reporte(org, inicio, fin, datos, cultivos, minimo, registros):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=(595,842), rightMargin=42, leftMargin=42, topMargin=45, bottomMargin=42)
    estilos = getSampleStyleSheet()
    estilos['Title'].textColor = colors.HexColor('#245b38')
    contenido = [Paragraph('INFORME DE CALIDAD DE PICADO', estilos['Title']), Spacer(1,15),
        Paragraph(f'<b>Organización:</b> {org}', estilos['Normal']),
        Paragraph(f'<b>Período analizado:</b> {inicio} al {fin}', estilos['Normal']),
        Paragraph(f'<b>Cultivos:</b> {", ".join(cultivos)}', estilos['Normal']),
        Paragraph(f'<b>Superficie mínima por registro:</b> {minimo:g} ha | <b>Registros:</b> {registros}', estilos['Normal']), Spacer(1,22)]
    filas = [['INDICADOR', 'RESULTADO']]
    filas += [[k,v] for k,v in datos.items()]
    tabla = Table(filas, colWidths=[315,195], rowHeights=[32]*len(filas))
    tabla.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#245b38')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.whitesmoke,colors.white]),('GRID',(0,0),(-1,-1),0.3,colors.lightgrey),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),12)]))
    contenido += [tabla, Spacer(1,25), Paragraph('Metodología: AutoTrac = superficie con AutoTrac / superficie total. Combustible = litros totales / hectáreas totales. Constituyentes = superficie de registros con al menos un constituyente informado. Producción húmeda = suma de peso húmedo total.', estilos['Normal']), Spacer(1,10), Paragraph('Fuente: exportación Excel de operaciones de picado. Resultados sujetos a la calidad de los datos cargados.', estilos['Italic'])]
    doc.build(contenido)
    return buf.getvalue()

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

st.title('🌽 Informe de calidad de picado')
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
st.subheader('Registros incluidos')
st.dataframe(filtrado[[c for c in ['Clientes','Granjas','Campos','Tipo de cultivo','Superficie cosechada','AutoTrac™','Peso húmedo total'] if c in filtrado.columns]], hide_index=True, use_container_width=True)
reporte = pdf_reporte(org, inicio, fin, indicadores, cultivos, minimo, len(filtrado))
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
