"""Tableau de bord Streamlit du projet Territoires oubliés.

Lancer depuis la racine du dépôt :
    streamlit run app/app.py
"""

from __future__ import annotations

import json

import calculs
import donnees
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

st.set_page_config(
    page_title="Territoires oubliés",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Charte graphique ---------------------------------------------------------
NAVY = "#1f3a5f"
ENCRE = "#1d2433"
GRIS = "#6b7280"
GRILLE = "#e5e7eb"
SEQ = ["#e8eef6", "#c3d3e8", "#94b2d6", "#6390c2", "#3d6fa8", "#27548a", "#1f3a5f"]
CATEGORIELLE = ["#2f6db5", "#e07b39", "#2a9d8f", "#c9a227", "#8e5bb5", "#d1495b"]
COULEUR_COMPOSANTES = {
    "Difficulté d'accès": "#2f6db5",
    "Population concernée": "#e07b39",
    "Besoins": "#2a9d8f",
}

pio.templates["to"] = go.layout.Template(
    layout=go.Layout(
        font={"family": "Inter, Segoe UI, sans-serif", "size": 13, "color": ENCRE},
        paper_bgcolor="white",
        plot_bgcolor="white",
        colorway=CATEGORIELLE,
        title={"font": {"size": 15, "color": ENCRE}, "x": 0, "xanchor": "left"},
        xaxis={"gridcolor": GRILLE, "zeroline": False, "linecolor": GRILLE},
        yaxis={"gridcolor": GRILLE, "zeroline": False, "linecolor": GRILLE},
        hoverlabel={"bgcolor": "white", "font": {"color": ENCRE}},
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
    )
)
pio.templates.default = "to"

st.markdown(
    f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText {{ font-family: 'Inter', 'Segoe UI', sans-serif; }}
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ visibility: hidden; }}
.block-container {{ padding-top: 3.4rem; padding-bottom: 2rem; max-width: 1400px; }}
.bandeau {{
  background: linear-gradient(90deg, {NAVY} 0%, #2d5282 100%);
  color: #fff; border-radius: 10px; padding: 22px 28px; margin-bottom: 18px;
}}
.bandeau h1 {{ color: #fff; font-size: 1.75rem; font-weight: 700; margin: 0; padding: 0; }}
.bandeau p {{ color: #d6e0ee; margin: 6px 0 0 0; font-size: 0.95rem; }}
.etiquette {{
  display: inline-block; font-size: 0.75rem; font-weight: 600; letter-spacing: .04em;
  text-transform: uppercase; padding: 3px 10px; border-radius: 999px; margin-top: 12px;
}}
.etiquette.reel {{ background: #dcfce7; color: #166534; }}
.etiquette.demo {{ background: #fef3c7; color: #92400e; }}
.carte-kpi {{
  background: #fff; border: 1px solid {GRILLE}; border-left: 4px solid {NAVY};
  border-radius: 8px; padding: 14px 16px; min-height: 118px;
}}
.carte-kpi .lib {{ color: {GRIS}; font-size: 0.78rem; font-weight: 600; text-transform: uppercase; letter-spacing: .03em; }}
.carte-kpi .val {{ color: {ENCRE}; font-size: 1.7rem; font-weight: 700; line-height: 1.2; margin-top: 4px; }}
.carte-kpi .sous {{ color: {GRIS}; font-size: 0.82rem; margin-top: 2px; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 1px solid {GRILLE}; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 500; padding: 10px 16px; }}
.stTabs [aria-selected="true"] {{ color: {NAVY}; }}
section[data-testid="stSidebar"] {{ background: #f7f9fc; border-right: 1px solid {GRILLE}; }}
section[data-testid="stSidebar"] h2 {{ font-size: 0.8rem; text-transform: uppercase; letter-spacing: .05em; color: {GRIS}; margin-top: 1rem; }}
.note {{ color: {GRIS}; font-size: 0.85rem; }}
h3 {{ font-weight: 600; color: {ENCRE}; }}
</style>
""",
    unsafe_allow_html=True,
)

LIBELLES = {
    "score_priorite": "Score de priorité",
    "rang_priorite": "Rang",
    "difficulte_acces": "Difficulté d'accès",
    "population_concernee": "Population concernée",
    "besoins": "Besoins",
    "temps_ecole_marche_min": "École à pied (min)",
    "temps_ecole_vehicule_min": "École en véhicule (min)",
    "temps_sante_marche_min": "Santé à pied (min)",
    "temps_sante_vehicule_min": "Santé en véhicule (min)",
    "part_hors_seuil_ecole": "Part hors seuil école",
    "part_hors_seuil_sante": "Part hors seuil santé",
    "pop_hors_seuil_ecole": "Habitants hors seuil école",
    "pop_hors_seuil_sante": "Habitants hors seuil santé",
    "population": "Population",
    "densite_hab_km2": "Densité (hab/km²)",
    "distance_route_goudronnee_km": "Distance route goudronnée (km)",
    "taux_couverture_osm": "Couverture OSM",
    "taux_analphabetisme_10_plus_pct": "Analphabétisme 10 ans et + (%)",
    "part_eau_courante_pct": "Eau courante (%)",
    "taux_scolarisation_6_11_pct": "Scolarisation 6-11 ans (%)",
    "taux_prevalence_handicap_pct": "Handicap (%)",
    "profil": "Profil",
}


def lib(col: str) -> str:
    return LIBELLES.get(col, col)


def fmt_int(x: float) -> str:
    return "-" if pd.isna(x) else f"{x:,.0f}".replace(",", " ")


def kpi(col, libelle: str, valeur: str, sous: str = "") -> None:
    taille = "" if len(valeur) <= 12 else " style='font-size:1.15rem;padding-top:6px'"
    col.markdown(
        f'<div class="carte-kpi"><div class="lib">{libelle}</div>'
        f'<div class="val"{taille}>{valeur}</div><div class="sous">{sous}</div></div>',
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner="Chargement des données")
def charger():
    d = donnees.charger()
    return (
        d.communes,
        json.dumps(d.geojson),
        d.diagnostics,
        d.sensibilite_pipeline,
        d.config,
        d.demo,
        d.sources,
    )


@st.cache_data(show_spinner=False)
def sensibilite_cache(df_comp: pd.DataFrame, ref: tuple[float, float, float]):
    return calculs.sensibilite(df_comp, ref)


communes, geojson_txt, diagnostics, sens_pipeline, config, demo, sources = charger()
geojson = json.loads(geojson_txt)
_pts = [
    pt
    for f in geojson["features"]
    for poly in (
        [f["geometry"]["coordinates"]]
        if f["geometry"]["type"] == "Polygon"
        else f["geometry"]["coordinates"]
    )
    for pt in poly[0]
]
CENTRE = {
    "lon": (min(p[0] for p in _pts) + max(p[0] for p in _pts)) / 2,
    "lat": (min(p[1] for p in _pts) + max(p[1] for p in _pts)) / 2,
}
cfg_score = config.get("score", {})
cfg_seuils = config.get("seuils_minutes", {})
W_DEFAUT = (
    float(cfg_score.get("w1_difficulte_acces", 0.4)),
    float(cfg_score.get("w2_population_concernee", 0.4)),
    float(cfg_score.get("w3_besoins", 0.2)),
)

# --- Barre latérale -----------------------------------------------------------
with st.sidebar:
    st.markdown(
        f"<div style='font-weight:700;font-size:1.15rem;color:{NAVY}'>Territoires oubliés</div>"
        f"<div class='note'>Province d'Al Hoceïma, 36 communes</div>",
        unsafe_allow_html=True,
    )

    st.header("Pondération du score")
    for cle, val in zip(("w1", "w2", "w3"), W_DEFAUT):
        st.session_state.setdefault(cle, val)
    w1 = st.slider("Difficulté d'accès (w1)", 0.0, 1.0, step=0.05, key="w1")
    w2 = st.slider("Population concernée (w2)", 0.0, 1.0, step=0.05, key="w2")
    w3 = st.slider("Besoins HCP (w3)", 0.0, 1.0, step=0.05, key="w3")
    n1, n2, n3 = calculs.normaliser_poids(w1, w2, w3)
    st.caption(f"Poids appliqués : {n1:.2f} / {n2:.2f} / {n3:.2f}")
    if st.button("Poids par défaut", use_container_width=True):
        for cle, val in zip(("w1", "w2", "w3"), W_DEFAUT):
            st.session_state[cle] = val
        st.rerun()

    st.header("Filtres")
    profils_dispo = sorted(communes["profil"].dropna().unique())
    profils = st.multiselect("Profil", profils_dispo, default=profils_dispo)
    types = st.multiselect(
        "Type de commune", ["rurale", "urbaine"], default=["rurale", "urbaine"]
    )
    pop_max = int(communes["population"].max())
    pop_min = st.slider("Population minimale", 0, pop_max, 0, step=500)
    top_n = st.slider("Communes prioritaires affichées", 3, 20, 10)

# --- Calculs ------------------------------------------------------------------
scores = calculs.scorer(communes, w1, w2, w3)
ref = calculs.scorer(communes, *W_DEFAUT)[["commune", "rang_priorite"]].rename(
    columns={"rang_priorite": "rang_reference"}
)
scores = scores.merge(ref, on="commune")
scores["evolution_rang"] = scores["rang_reference"] - scores["rang_priorite"]
filtre = scores[
    scores["profil"].isin(profils)
    & scores["type_commune"].isin(types)
    & (scores["population"] >= pop_min)
].sort_values("rang_priorite")

# --- En-tête ------------------------------------------------------------------
etiquette = (
    '<span class="etiquette demo">Données de démonstration</span>'
    if demo
    else '<span class="etiquette reel">Résultats du pipeline</span>'
)
st.markdown(
    f"""<div class="bandeau"><h1>Territoires oubliés</h1>
<p>Accessibilité aux écoles et aux centres de santé, province d'Al Hoceïma</p>{etiquette}</div>""",
    unsafe_allow_html=True,
)
if demo:
    st.warning(
        "Valeurs fictives. Lancez le pipeline pour remplir data/processed/, "
        "puis rechargez la page."
    )

if filtre.empty:
    st.error("Aucune commune ne correspond aux filtres.")
    st.stop()

pop_tot = filtre["population"].sum()
hors_e = filtre["pop_hors_seuil_ecole"].sum()
hors_s = filtre["pop_hors_seuil_sante"].sum()
seuil_e = cfg_seuils.get("ecole_pied_max", 45)
seuil_s = cfg_seuils.get("sante_vehicule_max", 60)
k1, k2, k3, k4, k5 = st.columns(5)
kpi(k1, "Communes", f"{len(filtre)} / {len(scores)}", "après filtres")
kpi(k2, "Population", fmt_int(pop_tot), "estimation WorldPop")
kpi(
    k3,
    "Hors seuil école",
    f"{hors_e / pop_tot:.0%}" if pop_tot else "-",
    f"{fmt_int(hors_e)} hab., plus de {seuil_e} min à pied",
)
kpi(
    k4,
    "Hors seuil santé",
    f"{hors_s / pop_tot:.0%}" if pop_tot else "-",
    f"{fmt_int(hors_s)} hab., plus de {seuil_s} min en véhicule",
)
kpi(
    k5,
    "Commune prioritaire",
    filtre.iloc[0]["commune"],
    f"score {filtre.iloc[0]['score_priorite']:.2f}",
)
st.write("")

onglets = st.tabs(
    [
        "Carte",
        "Classement",
        "Accès et besoins",
        "Sensibilité",
        "Profils",
        "Fiche commune",
        "Méthode et export",
    ]
)

HOVER = {
    "_cle": False,
    "rang_priorite": True,
    "score_priorite": ":.2f",
    "temps_ecole_marche_min": ":.0f",
    "temps_sante_vehicule_min": ":.0f",
    "part_hors_seuil_ecole": ":.0%",
    "part_hors_seuil_sante": ":.0%",
    "population": ":,.0f",
    "profil": True,
}

# --- Carte --------------------------------------------------------------------
with onglets[0]:
    c1, c2 = st.columns([3, 1])
    with c2:
        couche = st.selectbox(
            "Indicateur",
            [
                "score_priorite",
                "temps_ecole_marche_min",
                "temps_sante_vehicule_min",
                "part_hors_seuil_ecole",
                "part_hors_seuil_sante",
                "besoins",
                "densite_hab_km2",
                "distance_route_goudronnee_km",
                "taux_couverture_osm",
                "profil",
            ],
            format_func=lib,
        )
        fond = st.selectbox(
            "Fond de carte",
            ["open-street-map", "carto-positron", "white-bg"],
            format_func={
                "open-street-map": "OpenStreetMap",
                "carto-positron": "Clair",
                "white-bg": "Aucun",
            }.get,
        )
        montrer_top = st.checkbox(f"Numéroter le top {top_n}", value=True)
        st.markdown(
            "<p class='note'>Survol : détail de la commune. "
            "Gris : commune exclue par les filtres.</p>",
            unsafe_allow_html=True,
        )
        st.markdown(f"**Top {min(5, len(filtre))}**")
        for _, r in filtre.head(5).iterrows():
            st.markdown(
                f"<div style='display:flex;justify-content:space-between;"
                f"border-bottom:1px solid {GRILLE};padding:4px 0'>"
                f"<span>{int(r['rang_priorite'])}. {r['commune']}</span>"
                f"<span style='color:{GRIS}'>{r['score_priorite']:.2f}</span></div>",
                unsafe_allow_html=True,
            )
    with c1:
        commun = {
            "geojson": geojson,
            "locations": "_cle",
            "featureidkey": "properties._cle",
            "hover_name": "commune",
            "hover_data": HOVER,
            "labels": LIBELLES,
            "map_style": fond,
            "center": CENTRE,
            "zoom": 8.4,
        }
        if couche == "profil":
            fig = px.choropleth_map(
                filtre,
                color="profil",
                category_orders={"profil": sorted(scores["profil"].unique())},
                color_discrete_sequence=CATEGORIELLE,
                opacity=0.75,
                **commun,
            )
        else:
            fig = px.choropleth_map(
                filtre,
                color=couche,
                color_continuous_scale=SEQ,
                opacity=0.8,
                **commun,
            )
        fig.update_traces(marker_line_color="white", marker_line_width=1)
        masquees = scores[~scores["commune"].isin(filtre["commune"])]
        if not masquees.empty:
            fig.add_trace(
                go.Choroplethmap(
                    geojson=geojson,
                    locations=masquees["_cle"],
                    featureidkey="properties._cle",
                    z=[0] * len(masquees),
                    colorscale=[[0, "#d1d5db"], [1, "#d1d5db"]],
                    showscale=False,
                    marker_opacity=0.5,
                    text=masquees["commune"],
                    hovertemplate="%{text} (exclue)<extra></extra>",
                )
            )
        if montrer_top:
            top = filtre.head(top_n)
            fig.add_trace(
                go.Scattermap(
                    lat=top["lat"],
                    lon=top["lon"],
                    mode="markers+text",
                    marker={"size": 20, "color": "white", "opacity": 0.95},
                    text=top["rang_priorite"].astype(str),
                    textfont={"size": 11, "color": NAVY},
                    hovertext=top["commune"],
                    hoverinfo="text",
                    showlegend=False,
                )
            )
        fig.update_layout(
            height=620,
            margin={"l": 0, "r": 0, "t": 0, "b": 0},
            legend={"title": None, "bgcolor": "rgba(255,255,255,0.85)"},
            coloraxis_colorbar={
                "x": 0.99,
                "xanchor": "right",
                "y": 0.97,
                "yanchor": "top",
                "len": 0.45,
                "thickness": 10,
                "bgcolor": "rgba(255,255,255,0.85)",
                "title": {"text": lib(couche), "side": "top"},
            },
        )
        st.plotly_chart(fig, use_container_width=True)
    st.caption("Fond de carte : © contributeurs OpenStreetMap, © CARTO.")

# --- Classement ---------------------------------------------------------------
with onglets[1]:
    st.subheader("Classement des communes")
    st.markdown(
        f"<p class='note'>Score = {n1:.2f} × accès + {n2:.2f} × population + "
        f"{n3:.2f} × besoins. Chaque composante est ramenée entre 0 et 1.</p>",
        unsafe_allow_html=True,
    )
    top = filtre.head(top_n).copy()
    contrib = pd.DataFrame(
        {
            "commune": top["commune"],
            "Difficulté d'accès": n1 * top["difficulte_acces"],
            "Population concernée": n2 * top["population_concernee"],
            "Besoins": n3 * top["besoins"],
        }
    ).melt(id_vars="commune", var_name="Composante", value_name="Contribution")
    fig = px.bar(
        contrib,
        y="commune",
        x="Contribution",
        color="Composante",
        orientation="h",
        color_discrete_map=COULEUR_COMPOSANTES,
        category_orders={"commune": top["commune"].tolist()},
        labels={"commune": "", "Contribution": "Contribution au score"},
    )
    fig.update_traces(marker_line_color="white", marker_line_width=1.5, offsetgroup="0")
    fig.update_layout(
        height=max(320, 36 * len(top)),
        legend={"orientation": "h", "y": 1.06, "x": 0, "title": None},
        margin={"l": 0, "r": 10, "t": 30, "b": 0},
        bargap=0.3,
        barmode="stack",
    )
    st.plotly_chart(fig, use_container_width=True)

    tableau = filtre[
        [
            "rang_priorite",
            "evolution_rang",
            "commune",
            "profil",
            "score_priorite",
            "difficulte_acces",
            "population_concernee",
            "besoins",
            "temps_ecole_marche_min",
            "temps_sante_vehicule_min",
            "pop_hors_seuil_ecole",
            "pop_hors_seuil_sante",
            "population",
        ]
    ]
    st.dataframe(
        tableau,
        hide_index=True,
        use_container_width=True,
        height=460,
        column_config={
            "rang_priorite": st.column_config.NumberColumn("Rang", format="%d"),
            "evolution_rang": st.column_config.NumberColumn(
                "Écart de rang",
                help="Places gagnées (+) ou perdues (-) par rapport aux poids par défaut",
                format="%+d",
            ),
            "commune": "Commune",
            "profil": "Profil",
            "score_priorite": st.column_config.ProgressColumn(
                "Score", min_value=0, max_value=1, format="%.2f"
            ),
            "difficulte_acces": st.column_config.NumberColumn("Accès", format="%.2f"),
            "population_concernee": st.column_config.NumberColumn(
                "Population", format="%.2f"
            ),
            "besoins": st.column_config.NumberColumn("Besoins", format="%.2f"),
            "temps_ecole_marche_min": st.column_config.NumberColumn(
                "École à pied (min)", format="%.0f"
            ),
            "temps_sante_vehicule_min": st.column_config.NumberColumn(
                "Santé en véhicule (min)", format="%.0f"
            ),
            "pop_hors_seuil_ecole": st.column_config.NumberColumn(
                "Hors seuil école", format="%d"
            ),
            "pop_hors_seuil_sante": st.column_config.NumberColumn(
                "Hors seuil santé", format="%d"
            ),
            "population": st.column_config.NumberColumn("Habitants", format="%d"),
        },
    )
    st.download_button(
        "Télécharger le classement (CSV)",
        tableau.to_csv(index=False).encode("utf-8-sig"),
        "classement_communes.csv",
        "text/csv",
    )

# --- Accès et besoins ---------------------------------------------------------
with onglets[2]:
    st.subheader("Enclavement et besoins")
    rho = calculs.spearman(scores["difficulte_acces"], scores["besoins"])
    a, b = st.columns([1, 3])
    with a:
        kpi(st, "Corrélation de Spearman", f"{rho:.2f}", "accès / besoins, 36 communes")
        st.write("")
        st.markdown(
            "<p class='note'>Proche de 1 : les communes enclavées sont aussi celles "
            "qui ont le plus de besoins. Proche de 0 : pas de lien.</p>",
            unsafe_allow_html=True,
        )
    with b:
        fig = px.scatter(
            filtre,
            x="difficulte_acces",
            y="besoins",
            size="population",
            color="profil",
            category_orders={"profil": sorted(scores["profil"].unique())},
            color_discrete_sequence=CATEGORIELLE,
            hover_name="commune",
            hover_data={"rang_priorite": True, "population": ":,.0f"},
            labels=LIBELLES,
            size_max=36,
        )
        fig.update_traces(
            marker={"line": {"width": 1.5, "color": "white"}, "opacity": 0.85}
        )
        fig.add_hline(y=0.5, line_dash="dot", line_color="#9ca3af")
        fig.add_vline(x=0.5, line_dash="dot", line_color="#9ca3af")
        for _, r in filtre.head(5).iterrows():
            fig.add_annotation(
                x=r["difficulte_acces"],
                y=r["besoins"],
                text=r["commune"],
                showarrow=False,
                yshift=15,
                font={"size": 11},
            )
        fig.update_layout(
            height=540,
            xaxis_range=[-0.05, 1.08],
            yaxis_range=[-0.05, 1.12],
            legend={"title": None, "orientation": "h", "y": -0.15},
            margin={"t": 20},
        )
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            "Taille des points : population. Les 5 premières communes sont nommées."
        )

# --- Sensibilité --------------------------------------------------------------
with onglets[3]:
    st.subheader("Stabilité du classement selon les poids")
    st.markdown(
        "<p class='note'>36 combinaisons de poids (pas de 0,1, chaque poids au moins 0,1), "
        "comparées au classement obtenu avec les poids choisis à gauche.</p>",
        unsafe_allow_html=True,
    )
    scen, stab = sensibilite_cache(
        communes[["commune", *calculs.COMPOSANTES]],
        (round(n1, 4), round(n2, 4), round(n3, 4)),
    )
    toujours_top5 = stab[stab["top5_frequence_pct"] == 100].index.tolist()
    s1, s2, s3 = st.columns(3)
    kpi(
        s1,
        "Spearman moyen",
        f"{scen['correlation_spearman'].mean():.2f}",
        "1 = même classement",
    )
    kpi(
        s2,
        "Spearman minimum",
        f"{scen['correlation_spearman'].min():.2f}",
        "pire scénario",
    )
    kpi(
        s3,
        "Toujours dans le top 5",
        str(len(toujours_top5)),
        ", ".join(toujours_top5) if toujours_top5 else "aucune commune",
    )
    st.write("")

    a, b = st.columns(2)
    with a:
        fig = px.scatter(
            scen,
            x="w1_acces",
            y="w2_population",
            color="correlation_spearman",
            color_continuous_scale=SEQ,
            range_color=[float(scen["correlation_spearman"].min()), 1.0],
            hover_data={"w3_besoins": True, "correlation_spearman": ":.3f"},
            labels={
                "w1_acces": "w1 (accès)",
                "w2_population": "w2 (population)",
                "correlation_spearman": "Spearman",
                "w3_besoins": "w3 (besoins)",
            },
            title="Corrélation par scénario de poids",
        )
        fig.update_traces(
            marker={
                "size": 18,
                "symbol": "square",
                "line": {"width": 1.5, "color": "white"},
            }
        )
        fig.update_layout(height=440)
        st.plotly_chart(fig, use_container_width=True)
    with b:
        st_top = stab.head(15).reset_index()
        fig = go.Figure()
        for _, r in st_top.iterrows():
            fig.add_shape(
                type="line",
                x0=r["rang_min"],
                x1=r["rang_max"],
                y0=r["commune"],
                y1=r["commune"],
                line={"color": "#c3d3e8", "width": 7},
            )
        fig.add_trace(
            go.Scatter(
                x=st_top["rang_reference"],
                y=st_top["commune"],
                mode="markers",
                marker={
                    "size": 10,
                    "color": NAVY,
                    "line": {"width": 1.5, "color": "white"},
                },
                name="Rang actuel",
                customdata=st_top[["rang_min", "rang_max", "top5_frequence_pct"]],
                hovertemplate=(
                    "%{y}<br>Rang : %{x}<br>Plage : %{customdata[0]} à %{customdata[1]}"
                    "<br>Top 5 : %{customdata[2]} % des scénarios<extra></extra>"
                ),
            )
        )
        fig.update_yaxes(
            autorange="reversed",
            categoryorder="array",
            categoryarray=st_top["commune"].tolist(),
        )
        fig.update_layout(
            title="Rang minimum et maximum, 15 premières communes",
            xaxis_title="Rang",
            height=440,
            showlegend=False,
        )
        st.plotly_chart(fig, use_container_width=True)

    st.dataframe(
        stab.reset_index(),
        hide_index=True,
        use_container_width=True,
        column_config={
            "commune": "Commune",
            "rang_reference": "Rang actuel",
            "rang_moyen": "Rang moyen",
            "rang_min": "Rang min",
            "rang_max": "Rang max",
            "ecart_type_rang": "Écart-type",
            "top5_frequence_pct": st.column_config.NumberColumn(
                "Top 5 (%)", format="%.0f"
            ),
            "top10_frequence_pct": st.column_config.NumberColumn(
                "Top 10 (%)", format="%.0f"
            ),
        },
    )
    if sens_pipeline is not None:
        with st.expander("Fichier sensibilite_poids.csv du pipeline"):
            st.dataframe(sens_pipeline, hide_index=True, use_container_width=True)

# --- Profils ------------------------------------------------------------------
with onglets[4]:
    st.subheader("Profils de vulnérabilité (K-means)")
    if diagnostics is not None and not diagnostics.empty:
        k_ret = (
            int(diagnostics.loc[diagnostics["k_retenu"].astype(bool), "k"].iloc[0])
            if "k_retenu" in diagnostics
            else None
        )
        a, b = st.columns(2)
        for col, y, titre in (
            (a, "inertia", "Inertie (méthode du coude)"),
            (b, "silhouette", "Indice de silhouette"),
        ):
            fig = px.line(diagnostics, x="k", y=y, markers=True, title=titre)
            fig.update_traces(line={"width": 2, "color": NAVY}, marker={"size": 8})
            if k_ret:
                fig.add_vline(x=k_ret, line_dash="dot", line_color="#e07b39")
            fig.update_layout(height=280, yaxis_title=None, xaxis={"dtick": 1})
            col.plotly_chart(fig, use_container_width=True)
        if k_ret:
            st.markdown(
                f"<p class='note'>k retenu : {k_ret} (silhouette la plus haute entre 3 et 6).</p>",
                unsafe_allow_html=True,
            )

    vars_prof = [
        "temps_ecole_marche_min",
        "temps_sante_vehicule_min",
        "population",
        "densite_hab_km2",
        "besoins",
        "score_priorite",
    ]
    z = scores[vars_prof].apply(lambda s: (s - s.mean()) / (s.std() or 1))
    z["profil"] = scores["profil"]
    zmoy = z.groupby("profil").mean()
    fig = px.imshow(
        zmoy.rename(columns=lib),
        color_continuous_scale=["#2f6db5", "#f3f4f6", "#d1495b"],
        color_continuous_midpoint=0,
        text_auto=".1f",
        aspect="auto",
        labels={"color": "écart-type"},
        title="Écart à la moyenne provinciale (rouge : au-dessus, bleu : en dessous)",
    )
    fig.update_layout(
        height=170 + 60 * len(zmoy),
        yaxis_title=None,
        xaxis_title=None,
        coloraxis_colorbar={"thickness": 12},
    )
    st.plotly_chart(fig, use_container_width=True)

    resume = (
        scores.groupby("profil")
        .agg(communes=("commune", "count"), **{v: (v, "mean") for v in vars_prof})
        .round(1)
    )
    resume["liste"] = [
        ", ".join(g.sort_values("rang_priorite")["commune"])
        for _, g in scores.groupby("profil")
    ]
    st.dataframe(
        resume.reset_index().rename(
            columns={
                "profil": "Profil",
                "communes": "Communes",
                "liste": "Liste",
                **{v: lib(v) for v in vars_prof},
            }
        ),
        hide_index=True,
        use_container_width=True,
    )

# --- Fiche commune ------------------------------------------------------------
with onglets[5]:
    choix = st.selectbox("Commune", scores.sort_values("rang_priorite")["commune"])
    r = scores.set_index("commune").loc[choix]
    st.subheader(f"{choix}")
    st.markdown(
        f"<p class='note'>Rang {int(r['rang_priorite'])} sur {len(scores)} · "
        f"profil {r['profil']} · commune {r['type_commune']}</p>",
        unsafe_allow_html=True,
    )
    m1, m2, m3, m4 = st.columns(4)
    kpi(m1, "Score", f"{r['score_priorite']:.2f}", f"rang {int(r['rang_priorite'])}")
    kpi(
        m2,
        "École à pied",
        f"{r['temps_ecole_marche_min']:.0f} min",
        f"médiane {scores['temps_ecole_marche_min'].median():.0f} min",
    )
    kpi(
        m3,
        "Santé en véhicule",
        f"{r['temps_sante_vehicule_min']:.0f} min",
        f"médiane {scores['temps_sante_vehicule_min'].median():.0f} min",
    )
    kpi(m4, "Population", fmt_int(r["population"]), "estimation WorldPop")
    st.write("")

    indicateurs = [
        "temps_ecole_marche_min",
        "temps_ecole_vehicule_min",
        "temps_sante_marche_min",
        "temps_sante_vehicule_min",
        "part_hors_seuil_ecole",
        "part_hors_seuil_sante",
        "pop_hors_seuil_ecole",
        "pop_hors_seuil_sante",
        "distance_route_goudronnee_km",
        "taux_analphabetisme_10_plus_pct",
        "part_eau_courante_pct",
        "taux_scolarisation_6_11_pct",
        "taux_prevalence_handicap_pct",
        "densite_hab_km2",
        "taux_couverture_osm",
    ]
    indicateurs = [c for c in indicateurs if c in scores]
    fiche = pd.DataFrame(
        {
            "Indicateur": [lib(c) for c in indicateurs],
            choix: [r[c] for c in indicateurs],
            "Médiane province": [scores[c].median() for c in indicateurs],
        }
    )
    a, b = st.columns([3, 2])
    with a:
        st.dataframe(
            fiche.round(2), hide_index=True, use_container_width=True, height=560
        )
    with b:
        comp = pd.DataFrame(
            {
                "Composante": list(COULEUR_COMPOSANTES),
                "Valeur": [
                    r["difficulte_acces"],
                    r["population_concernee"],
                    r["besoins"],
                ],
            }
        )
        fig = px.bar(
            comp,
            x="Valeur",
            y="Composante",
            orientation="h",
            color="Composante",
            color_discrete_map=COULEUR_COMPOSANTES,
            range_x=[0, 1],
            text_auto=".2f",
            title="Composantes du score",
        )
        fig.update_layout(
            showlegend=False, height=250, yaxis_title=None, xaxis_title=None
        )
        st.plotly_chart(fig, use_container_width=True)
        conf = r.get("taux_couverture_osm", np.nan)
        if pd.notna(conf):
            niveau = "élevée" if conf >= 0.8 else "moyenne" if conf >= 0.5 else "faible"
            kpi(
                st,
                "Fiabilité OSM",
                f"{conf:.0%}",
                f"confiance {niveau} : part des écoles officielles présentes dans OSM",
            )

# --- Méthode et export --------------------------------------------------------
with onglets[6]:
    st.subheader("Calcul du score")
    st.latex(
        r"\text{Score} = w_1 \cdot \text{Accès} + w_2 \cdot \text{Population} + w_3 \cdot \text{Besoins}"
    )
    st.markdown(
        f"""
| Composante | Variables (normalisées 0-1) |
|---|---|
| Accès (w1) | 35 % accès école (temps à pied, part hors seuil), 45 % accès santé (temps en véhicule, part hors seuil), 20 % distance à la route goudronnée |
| Population (w2) | 40 % habitants hors seuil école, 40 % hors seuil santé, 20 % population rurale |
| Besoins (w3) | 30 % analphabétisme, 30 % absence d'eau courante, 20 % non-scolarisation 6-11 ans, 20 % handicap |

**Hypothèses** (config.yaml) : marche 4-5 km/h, route principale 60 km/h, secondaire 40-50 km/h, piste 15-20 km/h.
Seuils : école {cfg_seuils.get("ecole_pied_max", 45)} min à pied, santé {cfg_seuils.get("sante_vehicule_max", 60)} min en véhicule.
Poids par défaut : {W_DEFAUT[0]} / {W_DEFAUT[1]} / {W_DEFAUT[2]}.

**Limites** : WorldPop est une estimation, pas un recensement. OSM peut omettre des pistes ou des établissements.
Transport collectif et saisonnalité non pris en compte.
"""
    )
    st.subheader("Sources")
    st.markdown(
        "- HCP, RGPH 2024 : population, indicateurs socio-économiques, limites communales\n"
        "- OpenStreetMap : routes, écoles, centres de santé (© contributeurs OpenStreetMap, ODbL)\n"
        "- WorldPop 2020, 100 m (CC BY 4.0)\n"
        "- data.gov.ma : listes officielles des établissements scolaires et de santé"
    )
    st.subheader("Export")
    export = scores.drop(columns=["_cle", "lon", "lat"], errors="ignore").sort_values(
        "rang_priorite"
    )
    c1, c2, _ = st.columns([1, 1, 2])
    c1.download_button(
        "Communes (CSV)",
        export.to_csv(index=False).encode("utf-8-sig"),
        "territoires_oublies_communes.csv",
        "text/csv",
        use_container_width=True,
    )
    gj_export = json.loads(geojson_txt)
    par_cle = export.assign(
        _cle=scores.set_index("commune").loc[export["commune"], "_cle"].values
    ).set_index("_cle")
    for f in gj_export["features"]:
        p = f["properties"]
        if p["_cle"] in par_cle.index:
            for col, val in par_cle.loc[p["_cle"]].items():
                p[col] = (
                    None
                    if pd.isna(val)
                    else (val.item() if hasattr(val, "item") else val)
                )
        for tmp in ("_cle", "_nom", "_surface_km2", "_centre"):
            p.pop(tmp, None)
    c2.download_button(
        "Communes (GeoJSON)",
        json.dumps(gj_export, ensure_ascii=False).encode("utf-8"),
        "territoires_oublies_communes.geojson",
        "application/geo+json",
        use_container_width=True,
    )
    if demo:
        st.caption(
            "Données de démonstration : les exports contiennent des valeurs fictives."
        )

st.markdown(
    f"<hr style='border:none;border-top:1px solid {GRILLE};margin-top:2rem'>"
    "<p class='note'>Territoires oubliés · Khallou Yousra, Wissal Selmane, Hafsa El Mahdi · "
    "ENSA Al Hoceima · Datathon Data-Territoires 2026</p>",
    unsafe_allow_html=True,
)
