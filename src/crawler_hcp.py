"""
Script de collecte automatique (crawler / extracteur API) des indicateurs RGPH 2024
pour les 36 communes de la province d'Al Hoceima.
Source : Plateforme officielle HCP - RGPH 2024 (https://resultats2024.rgphapps.ma)
"""

import os
import json
import ssl
import urllib.request
import pandas as pd

# Désactivation vérification SSL pour compatibilité
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

BASE_URL = "https://resultats2024.rgphapps.ma"


def get_session():
    """Initialise la session et récupère le jeton CSRF de l'API Superset HCP."""
    cj = urllib.request.HTTPCookieProcessor()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), cj)
    csrf_req = urllib.request.Request(
        f"{BASE_URL}/api/v1/security/csrf_token/",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )
    with opener.open(csrf_req) as resp:
        csrf_token = json.loads(resp.read().decode("utf-8")).get("result")
    return opener, csrf_token


def fetch_table_data(opener, csrf_token, datasource_id, indicator_col, theme_name):
    """Interroge l'API pour extraire toutes les données de la province d'Al Hoceima."""
    print(f"Extraction du thème : {theme_name} (Dataset {datasource_id})...")
    payload = {
        "datasource": {"id": datasource_id, "type": "table"},
        "force": False,
        "queries": [
            {
                "filters": [{"col": "libelle_prov", "op": "==", "val": "Al Hoceima"}],
                "columns": [
                    "code_commune",
                    "libelle_commune",
                    "Milieu",
                    "Sexe",
                    {
                        "expressionType": "SQL",
                        "label": "Indicateur",
                        "sqlExpression": indicator_col,
                    },
                ],
                "metrics": [
                    {
                        "aggregate": "SUM",
                        "column": {"column_name": "Value(valeur indicateur)"},
                        "expressionType": "SIMPLE",
                        "label": "Valeur",
                    }
                ],
                "row_limit": 50000,
            }
        ],
        "result_format": "json",
        "result_type": "full",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CSRFToken": csrf_token,
    }

    req = urllib.request.Request(
        f"{BASE_URL}/api/v1/chart/data",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )

    with opener.open(req) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        rows = res.get("result", [{}])[0].get("data", [])
        df = pd.DataFrame(rows)
        # Filtrer uniquement les lignes communales (exclure le total province où code_commune est vide)
        df_communes = df[df["code_commune"].notna() & (df["code_commune"] != "")].copy()
        print(f"  -> {len(df_communes)} enregistrements communaux récupérés.")
        return df_communes


def main():
    # Création des répertoires conformes à l'architecture du projet
    raw_dir = os.path.join("data", "raw", "hcp")
    proc_dir = os.path.join("data", "processed")
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(proc_dir, exist_ok=True)

    opener, csrf_token = get_session()
    print("Connexion API HCP réussie. Jeton CSRF obtenu.")

    datasets_config = {
        "demographie": (107, '"Key(Nom indicateur)"'),
        "education": (110, '"Titre de l\'indicateur"'),
        "sante": (81, '"Key(Nom indicateur)"'),
        "habitat": (112, '"Key(Nom indicateur)"'),
        "activite": (111, '"Key(Nom indicateur)"'),
    }

    dfs = {}
    for name, (ds_id, col_expr) in datasets_config.items():
        df = fetch_table_data(opener, csrf_token, ds_id, col_expr, name)
        dfs[name] = df
        # Sauvegarde brute
        raw_path = os.path.join(raw_dir, f"rgph2024_al_hoceima_{name}.csv")
        df.to_csv(raw_path, index=False, encoding="utf-8-sig")
        print(f"  -> Fichier brut sauvegardé dans {raw_path}")

    print("\n--- Construction de la matrice consolidée des 36 communes ---")

    # 1. Base : Démographie
    df_demo = dfs["demographie"]

    # Pop totale (Milieu=Ensemble, Sexe=Ensemble, Indicateur=Population municipale)
    pop_tot = df_demo[
        (df_demo["Indicateur"] == "Population municipale")
        & (df_demo["Milieu"] == "Ensemble")
        & (df_demo["Sexe"] == "Ensemble")
    ][["code_commune", "libelle_commune", "Valeur"]].rename(
        columns={"Valeur": "population_totale"}
    )

    # Pop rurale
    pop_rur = df_demo[
        (df_demo["Indicateur"] == "Population municipale")
        & (df_demo["Milieu"] == "Rural")
        & (df_demo["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "population_rurale"})

    # Pop urbaine
    pop_urb = df_demo[
        (df_demo["Indicateur"] == "Population municipale")
        & (df_demo["Milieu"] == "Urbain")
        & (df_demo["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "population_urbaine"})

    # Part moins de 15 ans
    part_m15 = df_demo[
        (df_demo["Indicateur"] == "Part de la population de moins de 15 ans (%)")
        & (df_demo["Milieu"] == "Ensemble")
        & (df_demo["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "part_moins_15_ans_pct"})

    # Part 15-59 ans
    part_15_59 = df_demo[
        (df_demo["Indicateur"] == "Part de la population de 15-59 ans (%)")
        & (df_demo["Milieu"] == "Ensemble")
        & (df_demo["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "part_15_59_ans_pct"})

    # 2. Habitat
    df_hab = dfs["habitat"]
    menages = df_hab[
        (df_hab["Indicateur"] == "Nombre de ménages")
        & (df_hab["Milieu"] == "Ensemble")
        & (df_hab["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "nombre_menages"})

    dist_route = df_hab[
        (
            df_hab["Indicateur"]
            == "Distance moyenne des logements à la route goudronnée (Km)"
        )
        & (df_hab["Milieu"] == "Ensemble")
        & (df_hab["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(
        columns={"Valeur": "distance_route_goudronnee_km"}
    )

    eau = df_hab[
        (
            df_hab["Indicateur"]
            == "Part des ménages sédentaires disposant de l'eau courante (%)"
        )
        & (df_hab["Milieu"] == "Ensemble")
        & (df_hab["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "part_eau_courante_pct"})

    elec = df_hab[
        (
            df_hab["Indicateur"]
            == "Part des ménages sédentaires disposant de l'électricité (%)"
        )
        & (df_hab["Milieu"] == "Ensemble")
        & (df_hab["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "part_electricite_pct"})

    assainiss = df_hab[
        (
            df_hab["Indicateur"]
            == "Part des ménages sédentaires raccordés au réseau public d'assainissement (%)"
        )
        & (df_hab["Milieu"] == "Ensemble")
        & (df_hab["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "part_assainissement_pct"})

    # 3. Éducation
    df_edu = dfs["education"]
    scol = df_edu[
        (df_edu["Indicateur"] == "Taux de scolarisation des 6-11 ans en 2023/2024 (%)")
        & (df_edu["Milieu"] == "Ensemble")
        & (df_edu["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(
        columns={"Valeur": "taux_scolarisation_6_11_pct"}
    )

    analph = df_edu[
        (df_edu["Indicateur"] == "Taux d'analphabétisme des 10 ans et plus (%)")
        & (df_edu["Milieu"] == "Ensemble")
        & (df_edu["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(
        columns={"Valeur": "taux_analphabetisme_10_plus_pct"}
    )

    # 4. Santé
    df_san = dfs["sante"]
    handicap = df_san[
        (df_san["Indicateur"] == "Taux de prévalence du handicap (%)")
        & (df_san["Milieu"] == "Ensemble")
        & (df_san["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(
        columns={"Valeur": "taux_prevalence_handicap_pct"}
    )

    # 5. Activité économique
    df_act = dfs["activite"]
    activite = df_act[
        (df_act["Indicateur"] == "Taux d'activité des 15 ans et plus (%)")
        & (df_act["Milieu"] == "Ensemble")
        & (df_act["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "taux_activite_pct"})

    chomage = df_act[
        (df_act["Indicateur"] == "Taux de chômage (%)")
        & (df_act["Milieu"] == "Ensemble")
        & (df_act["Sexe"] == "Ensemble")
    ][["code_commune", "Valeur"]].rename(columns={"Valeur": "taux_chomage_pct"})

    # Fusion consolidée
    master = pop_tot.copy()
    for sub_df in [
        pop_rur,
        pop_urb,
        part_m15,
        part_15_59,
        menages,
        dist_route,
        eau,
        elec,
        assainiss,
        scol,
        analph,
        handicap,
        activite,
        chomage,
    ]:
        master = master.merge(sub_df, on="code_commune", how="left")

    # Remplissage pop rurale / urbaine pour communes 100% rurales ou urbaines
    master["population_rurale"] = master["population_rurale"].fillna(0)
    master["population_urbaine"] = master["population_urbaine"].fillna(0)

    # Part 60 ans et plus (calcul déduit)
    master["part_60_ans_et_plus_pct"] = (
        100.0 - master["part_moins_15_ans_pct"] - master["part_15_59_ans_pct"]
    ).round(1)

    # Tri par nom de commune
    master = master.sort_values(by="libelle_commune").reset_index(drop=True)

    # Sauvegarde de la matrice finale
    master_path = os.path.join(proc_dir, "hcp_communes_al_hoceima_rgph2024.csv")
    master.to_csv(master_path, index=False, encoding="utf-8-sig")

    excel_path = os.path.join(proc_dir, "hcp_communes_al_hoceima_rgph2024.xlsx")
    try:
        master.to_excel(excel_path, index=False)
        print(f"-> Fichier Excel consolidé : {excel_path}")
    except Exception as e:
        print("Excel write notice:", e)

    print(
        f"\n[SUCCÈS] Matrice communale générée avec {len(master)} communes et {len(master.columns)} colonnes !"
    )
    print(f"Fichier : {master_path}")
    print("\nAperçu des 10 premières communes :")
    print(
        master[
            [
                "code_commune",
                "libelle_commune",
                "population_totale",
                "distance_route_goudronnee_km",
                "taux_scolarisation_6_11_pct",
                "taux_prevalence_handicap_pct",
            ]
        ]
        .head(10)
        .to_string()
    )


if __name__ == "__main__":
    main()
