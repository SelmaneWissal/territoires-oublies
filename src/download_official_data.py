"""
Téléchargement et structuration des listes officielles d'établissements (data.gov.ma)
pour le contrôle de complétude d'OpenStreetMap (Exigence F13 du Datathon Territoires Oubliés).
"""

import os
import ssl
import urllib.request
import pandas as pd

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

RAW_DIR = os.path.join("data", "raw", "etablissements")
PROCESSED_DIR = os.path.join("data", "processed")
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

DOWNLOADS = {
    "primaire_public.xlsx": "https://data.gov.ma/data/fr/dataset/4de8f7dc-c536-44e8-93a8-3efd2aca2c52/resource/f1ac441c-01e5-4a63-ab3a-e45a930b9a07/download/etab_pub_primaire_juin-2023.xlsx",
    "collegial_public.xlsx": "https://data.gov.ma/data/fr/dataset/93f014c7-2b83-4fe9-b06b-48364bc8e8e8/resource/e13f4f7f-054e-4186-8197-bccf1bb251d2/download/etablissements_publics_collegial_juillet-2026.xlsx",
    "qualifiant_public.xlsx": "https://data.gov.ma/data/fr/dataset/17805f1b-6d88-41d5-ace9-bf0e4007e51f/resource/3ce45071-bbb1-49b4-b8b3-00065c3a0f2e/download/etablissement_publics_qualifiant_juillet-2026.xlsx",
    "hopitaux_sante_2025.xlsx": "https://data.gov.ma/data/fr/dataset/2932e8a4-272c-4101-80ef-85519de47e7c/resource/eedbf07a-29fb-4442-b504-37c152ba9402/download/liste-des-hopitaux-2025.xlsx",
    "cpge_public.xlsx": "https://data.gov.ma/data/fr/dataset/7a871c5e-28b4-43bc-ada6-28fe2e0aead0/resource/1b9011ae-89d8-47e7-8db6-84f4d829962a/download/etablissements_publics_cpge_juillet-2026.xlsx",
    "bts_public.xlsx": "https://data.gov.ma/data/fr/dataset/affd369c-a596-480b-9e5d-86921544f974/resource/a8f0fc87-7ff2-41b4-840f-e95b161cb354/download/etablissements_publics_bts_juillet-2026.xlsx",
    "geoportail_coordonnees.xlsx": "https://data.gov.ma/data/fr/dataset/ae610ab4-9300-41cd-876b-f66ff60cc05e/resource/6898670a-b11f-416a-8aa3-30692b2841a7/download/donnees-geoportail-open-data-2022.xlsx",
}


def download_files():
    for fname, url in DOWNLOADS.items():
        target = os.path.join(RAW_DIR, fname)
        if os.path.exists(target) and os.path.getsize(target) > 5000:
            print(f"[EXISTE DÉJÀ] {fname} ({os.path.getsize(target)} octets)")
            continue
        print(f"Téléchargement : {fname}...")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
                content = resp.read()
                with open(target, "wb") as f:
                    f.write(content)
            print(f"  -> Sauvegardé avec succès ({len(content)} octets)")
        except Exception as e:
            print(f"  -> Erreur de téléchargement : {e}")


def process_al_hoceima():
    all_etabs = []

    # 1. Écoles Primaires
    p_path = os.path.join(RAW_DIR, "primaire_public.xlsx")
    if os.path.exists(p_path):
        df_p = pd.read_excel(p_path)
        prov_col = "PROVINCE"
        comm_col = "COMMUNE"
        nom_col = "NOM_ETABL"

        hoc_p = df_p[
            df_p[prov_col].astype(str).str.contains("Hoceima", case=False, na=False)
        ].copy()
        for _, row in hoc_p.iterrows():
            all_etabs.append(
                {
                    "categorie": "Education",
                    "cycle": "Primaire",
                    "type_etablissement": "Ecole primaire publique",
                    "nom_etablissement": str(row[nom_col]).strip(),
                    "commune": str(row[comm_col]).replace(" (Mun.)", "").strip(),
                    "province": "Al Hoceima",
                    "source": "MENPS - data.gov.ma",
                }
            )
        print(f"Primaires Al Hoceima : {len(hoc_p)}")

    # 2. Collèges
    c_path = os.path.join(RAW_DIR, "collegial_public.xlsx")
    if os.path.exists(c_path):
        df_c = pd.read_excel(c_path)
        prov_col = "LL_PROV" if "LL_PROV" in df_c.columns else "PROVINCE"
        comm_col = "LL_COM" if "LL_COM" in df_c.columns else "COMMUNE"
        nom_col = "NOM_ETABL"

        hoc_c = df_c[
            df_c[prov_col].astype(str).str.contains("Hoceima", case=False, na=False)
        ].copy()
        for _, row in hoc_c.iterrows():
            all_etabs.append(
                {
                    "categorie": "Education",
                    "cycle": "Collegial",
                    "type_etablissement": "College public",
                    "nom_etablissement": str(row[nom_col]).strip(),
                    "commune": str(row[comm_col]).replace(" (Mun.)", "").strip(),
                    "province": "Al Hoceima",
                    "source": "MENPS - data.gov.ma",
                }
            )
        print(f"Collèges Al Hoceima : {len(hoc_c)}")

    # 3. Qualifiants (Lycées)
    q_path = os.path.join(RAW_DIR, "qualifiant_public.xlsx")
    if os.path.exists(q_path):
        df_q = pd.read_excel(q_path)
        prov_col = "LL_PROV" if "LL_PROV" in df_q.columns else "PROVINCE"
        comm_col = "LL_COM" if "LL_COM" in df_q.columns else "COMMUNE"
        nom_col = "NOM_ETABL"

        hoc_q = df_q[
            df_q[prov_col].astype(str).str.contains("Hoceima", case=False, na=False)
        ].copy()
        for _, row in hoc_q.iterrows():
            all_etabs.append(
                {
                    "categorie": "Education",
                    "cycle": "Qualifiant (Lycee)",
                    "type_etablissement": "Lycee qualifiant public",
                    "nom_etablissement": str(row[nom_col]).strip(),
                    "commune": str(row[comm_col]).replace(" (Mun.)", "").strip(),
                    "province": "Al Hoceima",
                    "source": "MENPS - data.gov.ma",
                }
            )
        print(f"Lycées Al Hoceima : {len(hoc_q)}")

    # 4. CPGE & BTS
    for f_name, t_label in [("cpge_public.xlsx", "CPGE"), ("bts_public.xlsx", "BTS")]:
        path = os.path.join(RAW_DIR, f_name)
        if os.path.exists(path):
            try:
                df = pd.read_excel(path)
                match = df[
                    df.astype(str).apply(
                        lambda r: r.str.contains("Hoceima", case=False).any(), axis=1
                    )
                ]
                for _, row in match.iterrows():
                    all_etabs.append(
                        {
                            "categorie": "Education",
                            "cycle": t_label,
                            "type_etablissement": t_label,
                            "nom_etablissement": str(row.iloc[0]).strip(),
                            "commune": "Al Hoceima",
                            "province": "Al Hoceima",
                            "source": "MENPS - data.gov.ma",
                        }
                    )
                print(f"{t_label} Al Hoceima : {len(match)}")
            except Exception:
                pass

    # 5. Santé (Hôpitaux, Centres de santé, Dispensaires)
    h_path = os.path.join(RAW_DIR, "hopitaux_sante_2025.xlsx")
    if os.path.exists(h_path):
        df_h = pd.read_excel(h_path, skiprows=2)
        hoc_h = df_h[
            df_h.iloc[:, 1].astype(str).str.contains("Al Hoceima", case=False, na=False)
        ].copy()
        type_mapping = {
            "CSU-1": "Centre de Sante Urbain niveau 1",
            "CSU-2": "Centre de Sante Urbain niveau 2",
            "CSR-1": "Centre de Sante Rural niveau 1",
            "CSR-2": "Centre de Sante Rural niveau 2",
            "DR": "Dispensaire Rural",
            "CRSR": "Centre de Reference Sante de Reproduction",
            "CDTMR": "Centre Maladies Respiratoires",
            "LSP": "Laboratoire de Sante Publique",
            "CHP": "Hopital Provincial",
            "CHR": "Hopital Regional",
            "HL": "Hopital Local",
        }
        for _, row in hoc_h.iterrows():
            comm = str(row.iloc[2]).replace(" (Mun.)", "").strip()
            nom = str(row.iloc[3]).strip()
            code_type = str(row.iloc[4]).strip()
            type_label = type_mapping.get(
                code_type, f"Etablissement de sante ({code_type})"
            )
            all_etabs.append(
                {
                    "categorie": "Sante",
                    "cycle": code_type,
                    "type_etablissement": type_label,
                    "nom_etablissement": nom,
                    "commune": comm,
                    "province": "Al Hoceima",
                    "source": "Ministere de la Sante - data.gov.ma",
                }
            )
        print(f"Santé Al Hoceima : {len(hoc_h)}")

    # Construction du dataframe final des établissements
    df_all = pd.DataFrame(all_etabs)

    out_csv = os.path.join(PROCESSED_DIR, "etablissements_officiels_al_hoceima.csv")
    out_xlsx = os.path.join(PROCESSED_DIR, "etablissements_officiels_al_hoceima.xlsx")

    df_all.to_csv(out_csv, index=False, encoding="utf-8-sig")
    df_all.to_excel(out_xlsx, index=False)

    print(
        f"\n[SUCCÈS] Total établissements officiels recensés à Al Hoceïma : {len(df_all)}"
    )
    print(f"  -> {out_csv}")
    print(f"  -> {out_xlsx}")
    print("\nRécapitulatif par catégorie et cycle :")
    print(df_all.groupby(["categorie", "type_etablissement"]).size())

    # 6. Coordonnées géoportail administrations
    geo_path = os.path.join(RAW_DIR, "geoportail_coordonnees.xlsx")
    if os.path.exists(geo_path):
        df_geo = pd.read_excel(geo_path)
        prov_c = [c for c in df_geo.columns if "Province" in c and "(fr)" in c][0]
        hoc_geo = df_geo[
            df_geo[prov_c].astype(str).str.contains("Hoceima", case=False, na=False)
        ].copy()

        # Extraction longitude / latitude depuis WKT (ex: POINT(-3.93 35.24))
        def parse_wkt(wkt_str):
            try:
                clean = (
                    str(wkt_str)
                    .replace("POINT", "")
                    .replace("(", "")
                    .replace(")", "")
                    .strip()
                )
                parts = clean.split()
                return float(parts[0]), float(parts[1])
            except (ValueError, IndexError):
                return None, None

        if "WKT" in hoc_geo.columns:
            hoc_geo[["longitude", "latitude"]] = (
                hoc_geo["WKT"].apply(parse_wkt).tolist()
            )

        out_geo_csv = os.path.join(
            PROCESSED_DIR, "coordonnees_administrations_al_hoceima.csv"
        )
        out_geo_xlsx = os.path.join(
            PROCESSED_DIR, "coordonnees_administrations_al_hoceima.xlsx"
        )
        hoc_geo.to_csv(out_geo_csv, index=False, encoding="utf-8-sig")
        hoc_geo.to_excel(out_geo_xlsx, index=False)
        print(
            f"\n[SUCCÈS] Coordonnées géoréférencées administrations Al Hoceïma : {len(hoc_geo)} points extraits !"
        )
        print(f"  -> {out_geo_csv}")


if __name__ == "__main__":
    download_files()
    process_al_hoceima()
