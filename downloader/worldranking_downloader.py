from datetime import datetime
import os
import sys
import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import worldranking

df = pd.read_csv("mapping/disciplines.csv")
df = df[df["worldathletics_ranking"].notnull()]

TARGETS = [
    ("world", None, "tmp/leads/world/{a}/{s}-{a}-{discipline}.csv"),
    ("area", "europe", "tmp/leads/area/{a}/europe/{s}-{a}-{discipline}.csv"),
    ("area", "africa", "tmp/leads/area/{a}/africa/{s}-{a}-{discipline}.csv"),
    ("area", "asia", "tmp/leads/area/{a}/asia/{s}-{a}-{discipline}.csv"),
    ("area", "north and central america", "tmp/leads/area/{a}/naca/{s}-{a}-{discipline}.csv"),
    ("area", "oceania", "tmp/leads/area/{a}/oceania/{s}-{a}-{discipline}.csv"),
    ("area", "south america", "tmp/leads/area/{a}/sa/{s}-{a}-{discipline}.csv"),
    ("countries", "ger", "tmp/leads/country/{a}/ger/{s}-{a}-{discipline}.csv"),
]

session = requests.Session()
try:
    context = worldranking.get_top_lists_context(session=session)
except Exception as exc:
    print(f"Failed to initialize World Athletics top-lists context: {exc}", file=sys.stderr)
    session.close()
    sys.exit(1)

saved_files = 0
year = datetime.now().year

try:
    for _, row in df.iterrows():
        discipline = row["worldathletics_ranking"]
        discipline_type = row["worldathletics_ranking_type"]

        sexes = ["men", "women"]
        age_groups = ["u20", "senior"]
        if discipline == "4x400-metres-relay":
            sexes.append("mixed")

        for a in age_groups:
            for s in sexes:
                if not worldranking.resolve_discipline_ids(discipline, s, context=context):
                    continue

                print(
                    f"python worldranking.py --type {discipline_type} --discipline {discipline} "
                    f"--sex {s} --ageCategory {a} --year {year} --regionType world "
                    f"--output tmp/leads/world/{a}/{s}-{a}-{discipline}.csv"
                )

                for region_type, region, output_tpl in TARGETS:
                    output_path = output_tpl.format(a=a, s=s, discipline=discipline)
                    try:
                        result_df = worldranking.download_top_list(
                            discipline_type=discipline_type,
                            discipline=discipline,
                            sex=s,
                            ageCategory=a,
                            year=year,
                            regionType=region_type,
                            region=region,
                            session=session,
                            context=context,
                        )
                    except RuntimeError as exc:
                        print(f"Error downloading {output_path}: {exc}", file=sys.stderr)
                        sys.exit(1)
                    except Exception as exc:
                        print(f"Warning: failed {output_path}: {exc}", file=sys.stderr)
                        continue

                    if result_df is None or result_df.empty:
                        continue

                    output_dir = os.path.dirname(output_path)
                    if output_dir and not os.path.exists(output_dir):
                        os.makedirs(output_dir, exist_ok=True)
                    result_df.to_csv(output_path, index=False)
                    saved_files += 1
finally:
    session.close()

if saved_files == 0:
    print("Error: no leads files were downloaded.", file=sys.stderr)
    sys.exit(1)
