import io
import json
import hashlib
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

st.title('🌽 Informe de calidad de picado')
st.caption('Alfalfa y ensilado de maíz | Reporte para clientes')
with st.sidebar:
    st.header('Identificación')
    asesor = st.text_input('Tu usuario X', placeholder='Ingresá tu X')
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
st.download_button('📄 Descargar informe PDF', reporte, file_name='calidad_picado_'+''.join(ch if ch.isalnum() else '_' for ch in org)+'.pdf', mime='application/pdf')
st.caption('El registro compartido requiere configurar una conexión persistente. La descarga por sí sola no confirma que el cliente haya recibido el PDF.')
# Registro local: útil en ejecución local; en Streamlit Cloud el disco puede ser efímero.
if st.button('Registrar informe generado'):
    registro = {'fecha_generacion':datetime.now().isoformat(timespec='seconds'),'usuario_x':asesor.strip(),'organizacion':org,'periodo_inicio':inicio,'periodo_fin':fin,'cultivos':cultivos,'min_ha':minimo,'registros':len(filtrado),'indicadores':indicadores,'archivo_sha256':hashlib.sha256(archivo.getvalue()).hexdigest()}
    try:
        with Path('registro_informes_picado.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(registro,ensure_ascii=False)+'\n')
        st.success('Informe registrado en archivo local registro_informes_picado.jsonl.')
    except OSError as e:
        st.error(f'No se pudo registrar: {e}')

