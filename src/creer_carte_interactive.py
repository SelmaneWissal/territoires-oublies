"""
Génération de la première carte interactive du projet Territoires Oubliés.
Croisement du découpage communal RGPH 2024, des indicateurs d'enclavement HCP,
et des coordonnées GPS des établissements publics.
Sortie : outputs/carte_interactive_al_hoceima.html
"""

import os
import json
import folium
from folium import plugins
import pandas as pd
import branca.colormap as cm

# Chemins
GEOJSON_PATH = os.path.join("data", "processed", "limites_communes_al_hoceima.geojson")
ADMIN_POINTS_PATH = os.path.join(
    "data", "processed", "coordonnees_administrations_al_hoceima.xlsx"
)
OUTPUT_DIR = "outputs"
OUTPUT_HTML = os.path.join(OUTPUT_DIR, "carte_interactive_al_hoceima.html")

os.makedirs(OUTPUT_DIR, exist_ok=True)


def main():
    print("Chargement des données géographiques et statistiques...")
    with open(GEOJSON_PATH, "r", encoding="utf-8") as f:
        geojson_data = json.load(f)

    # Centre géographique de la province d'Al Hoceima
    m = folium.Map(location=[35.12, -4.05], zoom_start=10, tiles=None)

    # 1. Fonds de carte (Sans clé d'API)
    folium.TileLayer(
        tiles="OpenStreetMap", name="Carte routière (OpenStreetMap)", control=True
    ).add_to(m)

    folium.TileLayer(
        tiles="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        attr="OpenTopoMap",
        name="Relief & Topographie (OpenTopoMap)",
        control=True,
    ).add_to(m)

    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri WorldImagery",
        name="Vue Satellite Réelle (Esri)",
        control=True,
    ).add_to(m)

    # 2. Palette de couleurs pour l'enclavement (Distance moyenne à la route goudronnée en km)
    # Vert (0 à 2 km : accessible) -> Jaune -> Orange -> Rouge vif (> 8 km : très enclavé)
    colormap = cm.LinearColormap(
        colors=["#2ca25f", "#ffeda0", "#feb24c", "#f03b20", "#bd0026"],
        index=[0, 2, 4, 7, 11],
        vmin=0,
        vmax=11,
        caption="Indice d'isolement : Distance moyenne des logements à la route goudronnée (km)",
    )
    colormap.add_to(m)

    def style_function(feature):
        props = feature.get("properties", {})
        dist = props.get("distance_route_goudronnee_km")
        if dist is None or pd.isna(dist):
            # Communes urbaines (centre urbain)
            fill_color = "#2b8cbe"
            fill_opacity = 0.4
        else:
            fill_color = colormap(float(dist))
            fill_opacity = 0.65
        return {
            "fillColor": fill_color,
            "color": "#1a252f",
            "weight": 1.5,
            "fillOpacity": fill_opacity,
        }

    def highlight_function(feature):
        return {"weight": 3.5, "color": "#f39c12", "fillOpacity": 0.85}

    # Infobulles interactives complètes
    tooltip = folium.GeoJsonTooltip(
        fields=[
            "name_fr",
            "name_ar",
            "population_totale",
            "population_rurale",
            "distance_route_goudronnee_km",
            "taux_scolarisation_6_11_pct",
            "taux_analphabetisme_10_plus_pct",
            "taux_prevalence_handicap_pct",
            "part_eau_courante_pct",
        ],
        aliases=[
            "Commune (FR) :",
            "Commune (AR) :",
            "Population totale (RGPH 2024) :",
            "Population rurale :",
            "Distance moy. route (km) :",
            "Scolarisation 6-11 ans (%) :",
            "Analphabétisme (%) :",
            "Prévalence handicap (%) :",
            "Accès eau courante (%) :",
        ],
        localize=True,
        sticky=False,
        labels=True,
        style="""
            background-color: #ffffff;
            border: 2px solid #1a252f;
            border-radius: 8px;
            box-shadow: 3px 3px 8px rgba(0,0,0,0.3);
            font-family: Arial, sans-serif;
            font-size: 12px;
            padding: 10px;
        """,
    )

    geojson_layer = folium.GeoJson(
        geojson_data,
        name="Communes d'Al Hoceïma (Choroplèthe Enclavement)",
        style_function=style_function,
        highlight_function=highlight_function,
        tooltip=tooltip,
    )
    geojson_layer.add_to(m)

    # 3. Ajout des points GPS des établissements publics
    if os.path.exists(ADMIN_POINTS_PATH):
        df_admin = pd.read_excel(ADMIN_POINTS_PATH)
        df_admin = df_admin[
            df_admin["latitude"].notna() & df_admin["longitude"].notna()
        ]
        print(f"Ajout de {len(df_admin)} points géoréférencés...")

        marker_cluster = plugins.MarkerCluster(
            name="Établissements & Services Publics (126 GPS)"
        ).add_to(m)

        for _, row in df_admin.iterrows():
            lat = row["latitude"]
            lon = row["longitude"]
            nom = str(row.get("Nom français", "Établissement public"))
            comm = str(row.get("Commune (fr)", ""))

            nom_lower = nom.lower()
            if any(
                k in nom_lower
                for k in ["santé", "hopital", "dispensaire", "médical", "croissant"]
            ):
                icon_color = "red"
                icon_name = "plus"
            elif any(
                k in nom_lower
                for k in [
                    "école",
                    "college",
                    "lycee",
                    "scolaire",
                    "formation",
                    "faculté",
                ]
            ):
                icon_color = "blue"
                icon_name = "book"
            elif any(
                k in nom_lower for k in ["tribunal", "gendarmerie", "police", "sureté"]
            ):
                icon_color = "darkblue"
                icon_name = "shield"
            else:
                icon_color = "green"
                icon_name = "building"

            popup_html = f"""
            <div style="font-family: Arial, sans-serif; font-size: 12px; min-width: 190px;">
                <b style="color: #2c3e50; font-size: 13px;">{nom}</b><br>
                <hr style="margin: 4px 0;">
                <b>Commune :</b> {comm}<br>
                <b>Coordonnées :</b> {lat:.4f}, {lon:.4f}
            </div>
            """
            folium.Marker(
                location=[lat, lon],
                popup=folium.Popup(popup_html, max_width=260),
                tooltip=nom,
                icon=folium.Icon(color=icon_color, icon=icon_name, prefix="fa"),
            ).add_to(marker_cluster)

    # 4. Contrôles et ergonomie
    plugins.Fullscreen(position="topleft").add_to(m)
    plugins.MiniMap(toggle_display=True, position="bottomleft").add_to(m)
    folium.LayerControl(position="topright", collapsed=False).add_to(m)

    # 5. Titre flottant sur la carte
    titre_html = """
    <div style="position: fixed; 
                bottom: 30px; right: 30px; width: 340px; height: 110px; 
                background-color: white; border:2px solid #2c3e50; border-radius: 8px; z-index:9999; 
                font-size:12px; padding: 10px; box-shadow: 4px 4px 10px rgba(0,0,0,0.3);">
        <b style="color: #2c3e50; font-size: 13px;">Territoires Oubliés — Al Hoceïma</b><br>
        <i>Cartographie de l'enclavement & des services publics</i><br>
        <span style="font-size: 11px; color: #555;">
        • <b>36 Communes</b> (Données officielles RGPH 2024)<br>
        • Vert = Faible distance à la route (< 2 km)<br>
        • Rouge = Fort enclavement (> 7 km à Bni Bouchibet, Ketama...)
        </span>
    </div>
    """
    m.get_root().html.add_child(folium.Element(titre_html))

    # Sauvegarde finale
    m.save(OUTPUT_HTML)
    print(f"\n[SUCCÈS] Carte interactive sauvegardée dans : {OUTPUT_HTML}")
    print(f"Taille du fichier : {os.path.getsize(OUTPUT_HTML)} octets")


if __name__ == "__main__":
    main()
