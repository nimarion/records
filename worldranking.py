import argparse
import json
import os
import re
import sys
import urllib.parse
import pandas as pd
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

TOP_LISTS_URL = "https://www.worldathletics.org/en/stats/top-lists"
BASE_URL = "https://www.worldathletics.org"
DEFAULT_TOP_LISTS_ACTION_ID = "409e60ff37361c2bd38b48037206a1a3216b701489"

AREA_CODE_MAP = {
    "africa": "AFR",
    "afr": "AFR",
    "asia": "ASI",
    "asi": "ASI",
    "europe": "EUR",
    "eur": "EUR",
    "north and central america": "NAM",
    "nacac": "NAM",
    "nam": "NAM",
    "oceania": "OCE",
    "oce": "OCE",
    "south america": "SAM",
    "sam": "SAM",
}

SEX_TO_GENDER_CODE = {
    "women": "w",
    "men": "m",
    "mixed": "x",
}

# Verified World Athletics top-lists discipline IDs (standard + short track where separate).
DISCIPLINE_IDS = {
    "50-metres": {"m": ["10230285", "10229549"], "w": ["10230286", "10229572"]},
    "60-metres": {"m": ["10229683"], "w": ["10229684"]},
    "100-metres": {"m": ["10229630"], "w": ["10229509"]},
    "200-metres": {"m": ["10229605", "10229552"], "w": ["10229510", "10229575"]},
    "300-metres": {"m": ["10229500", "10229553"], "w": ["10229515", "10229576"]},
    "400-metres": {"m": ["10229631", "10229554"], "w": ["10229511", "10229577"]},
    "600-metres": {"m": ["10229604", "10229600"], "w": ["10229602", "10229601"]},
    "800-metres": {"m": ["10229501", "10229556"], "w": ["10229512", "10229579"]},
    "1000-metres": {"m": ["10229606", "10229557"], "w": ["10229516", "10229580"]},
    "1500-metres": {"m": ["10229502", "10229558"], "w": ["10229513", "10229581"]},
    "one-mile": {"m": ["10229503", "10229559"], "w": ["10229517", "10229582"]},
    "2000-metres": {"m": ["10229632", "10229561"], "w": ["10229518", "10229583"]},
    "3000-metres": {"m": ["10229607", "10229560"], "w": ["10229519", "10229584"]},
    "5000-metres": {"m": ["10229609", "10229562"], "w": ["10229514", "10229586"]},
    "10000-metres": {"m": ["10229610"], "w": ["10229521"]},
    "50-metres-hurdles": {"m": ["10230274", "10229563"], "w": ["10230275", "10229587"]},
    "60-metres-hurdles": {"m": ["10230176", "10229565"], "w": ["10230177", "10229589"]},
    "100-metres-hurdles": {"w": ["10229522"]},
    "110-metres-hurdles": {"m": ["10229611"]},
    "300-metres-hurdles": {"m": ["10229718"], "w": ["10229719"]},
    "400-metres-hurdles": {"m": ["10229612"], "w": ["10229523"]},
    "2000-metres-steeplechase": {"m": ["10229613"], "w": ["10229525"]},
    "3000-metres-steeplechase": {"m": ["10229614"], "w": ["10229524"]},
    "4x100-metres-relay": {"m": ["204593"], "w": ["204594"], "x": ["10230439"]},
    "4x200-metres-relay": {"m": ["204601", "204602"], "w": ["204603", "204604"]},
    "4x400-metres-relay": {"m": ["204595", "204609"], "w": ["204596", "204610"], "x": ["10229988"]},
    "4x800-metres-relay": {"m": ["204605", "10229643"], "w": ["204607", "10229642"]},
    "high-jump": {"m": ["10229615"], "w": ["10229526"]},
    "pole-vault": {"m": ["10229616"], "w": ["10229527"]},
    "long-jump": {"m": ["10229617"], "w": ["10229528"]},
    "triple-jump": {"m": ["10229618"], "w": ["10229529"]},
    "shot-put": {"m": ["10229619"], "w": ["10229530"]},
    "discus-throw": {"m": ["10229620"], "w": ["10229531"]},
    "hammer-throw": {"m": ["10229621"], "w": ["10229532"]},
    "javelin-throw": {"m": ["10229636"], "w": ["10229533"]},
    "3000-metres-race-walk": {"m": ["10229776", "10229786"], "w": ["10229659", "10229682"]},
    "5000-metres-race-walk": {"m": ["10229644", "10229669"], "w": ["10229641", "10229787"]},
    "10000-metres-race-walk": {"m": ["10229637", "10229788"], "w": ["10229639"]},
    "20000-metres-race-walk": {"m": ["10229638"], "w": ["10229640"]},
    "5-kilometres-race-walk": {"m": ["10229624"], "w": ["10229546"]},
    "10-kilometres-race-walk": {"m": ["10229625"], "w": ["10229547"]},
    "20-kilometres-race-walk": {"m": ["10229508"], "w": ["10229535"]},
    "35-kilometres-race-walk": {"m": ["10229627"], "w": ["10229989"]},
    "50-kilometres-race-walk": {"m": ["10229628"], "w": ["10229603"]},
    "5-kilometres": {"m": ["204597"], "w": ["204598"]},
    "10-kilometres": {"m": ["10229507"], "w": ["10229537"]},
    "half-marathon": {"m": ["10229633"], "w": ["10229541"]},
    "marathon": {"m": ["10229634"], "w": ["10229534"]},
}

TECHNICAL_TYPES = {"jumps", "throws", "combined-events"}
TECHNICAL_SLUGS = {
    "high-jump",
    "pole-vault",
    "long-jump",
    "triple-jump",
    "shot-put",
    "discus-throw",
    "hammer-throw",
    "javelin-throw",
    "heptathlon",
    "decathlon",
    "pentathlon",
}

_CONTEXT_CACHE = None


def _check_challenge(text):
    if "<title>Challenge Validation</title>" in text or 'id="sec-cpt-if"' in text:
        raise RuntimeError(
            "Request to World Athletics was gated by an anti-bot challenge (Challenge Validation)."
        )


def parse_venue(venue):
    venue = venue.strip()
    parts = venue.split(", ")

    if len(parts) == 1:
        city, country = parse_country_and_city(parts[0])
        return pd.Series({"country": country, "city": city, "stadium": None})

    stadium = parts[0]
    rest = ", ".join(parts[1:])
    city, country = parse_country_and_city(rest)

    return pd.Series({"country": country, "city": city, "stadium": stadium})


def parse_country_and_city(country_and_city):
    cleaned = re.sub(r"\s*\(i\)\s*$", "", country_and_city.strip())
    regex = re.compile(r"(.+?)\s*\((\w+(?:\s+\w+)*)\)\s*$")
    match_result = regex.match(cleaned)
    if not match_result:
        fallback = re.compile(r"(.+?)\s*\((\w+(?:\s+\w+)*)\)")
        match_result = fallback.match(country_and_city)

    if not match_result:
        raise ValueError(f"Cannot parse country and city from {country_and_city}")

    city = match_result.group(1).strip()
    country = match_result.group(2).strip()

    return city, country


def performance_to_score(performance):
    perf = str(performance).strip().replace(",", ".")
    perf = re.sub(r"[^0-9:.]", "", perf)
    perf = re.sub(r"^:", "", perf)
    if not perf:
        return 0
    if ":" in perf:
        parts = perf.split(":")
        if len(parts) == 2:
            minutes = int(parts[0])
            if "." in parts[1]:
                sec, ms = parts[1].split(".", 1)
                return (minutes * 60 + int(sec)) * 1000 + int(ms.ljust(3, "0")[:3])
            return (minutes * 60 + int(parts[1])) * 1000
        if len(parts) == 3:
            hours = int(parts[0])
            minutes = int(parts[1])
            if "." in parts[2]:
                sec, ms = parts[2].split(".", 1)
                return (hours * 3600 + minutes * 60 + int(sec)) * 1000 + int(ms.ljust(3, "0")[:3])
            return (hours * 3600 + minutes * 60 + int(parts[2])) * 1000
    try:
        return int(round(float(perf) * 1000))
    except ValueError:
        return 0


def _slugify(text):
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return normalized


def _extract_rsc_text(html):
    pushes = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    return "".join(json.loads('"' + p + '"') for p in pushes)


def _find_top_lists_props(node):
    if isinstance(node, dict):
        if "disciplines" in node and "initialData" in node:
            return node
        for value in node.values():
            found = _find_top_lists_props(value)
            if found is not None:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _find_top_lists_props(item)
            if found is not None:
                return found
    return None


def get_top_lists_context(session=None):
    global _CONTEXT_CACHE
    if _CONTEXT_CACHE is not None:
        return _CONTEXT_CACHE

    own_session = session is None
    if own_session:
        session = requests.Session()

    try:
        resp = session.get(TOP_LISTS_URL, verify=False, timeout=30)
        resp.raise_for_status()
        html = resp.content.decode("utf-8", errors="replace")
        _check_challenge(html)

        rsc = _extract_rsc_text(html)
        props = None
        module_chunks = []

        for line in rsc.splitlines():
            if props is None and '"initialData"' in line and '"disciplines"' in line:
                m = re.match(r"^[0-9a-fA-F]+:(.*)$", line)
                if m:
                    try:
                        props = _find_top_lists_props(json.loads(m.group(1)))
                    except json.JSONDecodeError:
                        pass

        # Locate chunk paths from RSC module imports or HTML script tags
        for m in re.finditer(r':I\[\d+,(\[[^\]]+\]),"default"\]', rsc):
            try:
                chunks = json.loads(m.group(1))
                if any("/_next/static/chunks/" in c for c in chunks):
                    module_chunks.extend(chunks)
            except json.JSONDecodeError:
                pass

        if not module_chunks:
            module_chunks = re.findall(r'<script[^>]+src="([^"]+/_next/static/chunks/[^"]+)"', html)

        seen = set()
        ordered_chunks = []
        for c in module_chunks:
            if c not in seen:
                seen.add(c)
                ordered_chunks.append(c)

        action_id = None
        action_re = re.compile(
            r'createServerReference\("([0-9a-f]+)"[^)]*"getTopListsData"\)'
        )
        for chunk_path in reversed(ordered_chunks):
            chunk_url = chunk_path if chunk_path.startswith("http") else BASE_URL + chunk_path
            chunk_resp = session.get(chunk_url, verify=False, timeout=30)
            if not chunk_resp.ok:
                continue
            chunk_text = chunk_resp.content.decode("utf-8", errors="replace")
            match = action_re.search(chunk_text)
            if match:
                action_id = match.group(1)
                break

        translations = {
            m.group(1): m.group(2)
            for m in re.finditer(r'"(disc-\d+[^"]*)":\{"standard":"([^"]*)"', rsc)
        }

        _CONTEXT_CACHE = {
            "action_id": action_id or DEFAULT_TOP_LISTS_ACTION_ID,
            "disciplines": (props or {}).get("disciplines", []),
            "areas": (props or {}).get("areas", []),
            "translations": translations,
        }
        return _CONTEXT_CACHE
    finally:
        if own_session:
            session.close()


def resolve_discipline_ids(discipline, sex, context=None):
    gender_code = SEX_TO_GENDER_CODE[sex]
    slug = discipline.strip().lower()

    if slug in DISCIPLINE_IDS:
        return list(DISCIPLINE_IDS[slug].get(gender_code, []))

    if context and context.get("disciplines"):
        translations = context.get("translations", {})
        matched = []
        target_variants = {
            slug,
            slug.replace("one-mile", "mile"),
            re.sub(r"-metres\b", "m", slug),
        }
        for d in context["disciplines"]:
            if d.get("genderCode") != gender_code:
                continue
            did = str(d["id"])
            label = translations.get(f"disc-{did}-genderless") or translations.get(f"disc-{did}") or ""
            base_label = re.sub(r"\s+short\s+track$", "", label, flags=re.I)
            label_slug = _slugify(base_label.replace(",", ""))
            if label_slug in target_variants or re.sub(r"-metres\b", "m", label_slug) in target_variants:
                matched.append(did)
        if matched:
            return matched

    return []


def resolve_region(region_type, region, context=None):
    if region_type == "world":
        return "world", ""
    if region_type == "area":
        key = (region or "").strip().lower()
        if key in AREA_CODE_MAP:
            return "area", AREA_CODE_MAP[key]
        if context and context.get("areas"):
            for area in context["areas"]:
                if area.get("name", "").strip().lower() == key or area.get("code", "").strip().lower() == key:
                    return "area", area["code"]
        raise ValueError(f"Unknown area region: {region}")
    if region_type == "countries":
        return "federation", (region or "").strip().upper()
    raise ValueError(f"Unsupported regionType: {region_type}")


def parse_action_results(response_text):
    _check_challenge(response_text)
    for line in response_text.splitlines():
        match = re.match(r"^[0-9a-fA-F]+:(.*)$", line)
        if not match:
            continue
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict) and "results" in payload["data"]:
            return payload["data"]["results"]
    return []


def fetch_discipline_results(
    session,
    action_id,
    discipline_id,
    year,
    age_category,
    area_scope,
    region_code,
    limit_by_country=None,
):
    wa_age_category = "senior" if age_category == "all" else age_category
    payload = [
        {
            "mode": "season",
            "season": str(year),
            "disciplineId": str(discipline_id),
            "areaScope": area_scope,
            "regionCode": region_code,
            "ageCategory": wa_age_category,
            "timing": "automatic",
            "windReading": "regular",
            "bestResultsOnly": True,
            "limitByCountry": str(limit_by_country) if limit_by_country is not None else "all",
            "page": 1,
            "pageSize": 50,
            "startDate": "",
            "endDate": "",
        }
    ]
    response = session.post(
        TOP_LISTS_URL,
        headers={
            "Accept": "text/x-component",
            "Content-Type": "text/plain;charset=UTF-8",
            "Next-Action": action_id,
        },
        data=json.dumps(payload),
        verify=False,
        timeout=30,
    )
    response.raise_for_status()
    text = response.content.decode("utf-8", errors="replace")
    return parse_action_results(text)


def build_dataframe(
    raw_results,
    discipline,
    sex,
    region_type,
    region,
    age_category,
    discipline_type=None,
    rerank=False,
):
    if not raw_results:
        return None

    rows = []
    seen = set()
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        athlete = item.get("athlete") or {}
        name = (
            athlete.get("name")
            or " ".join(filter(None, [athlete.get("firstName"), athlete.get("lastName")]))
            or item.get("teamName")
            or ""
        ).strip()
        result_val = str(item.get("result") or "").strip()
        iso_date = str(item.get("ISODate") or "").strip()
        raw_venue = str(item.get("venue") or "").strip()
        if not result_val or not raw_venue:
            continue

        dedup_key = (name, result_val, iso_date, raw_venue)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        birth_date = athlete.get("ISOBirthDate")
        yob = pd.NA
        if birth_date:
            dt = pd.to_datetime(birth_date, errors="coerce")
            if pd.notna(dt):
                yob = int(dt.year)

        athlete_id = athlete.get("id")
        wa_id = int(athlete_id) if athlete_id not in (None, "", 0) else pd.NA

        rows.append(
            {
                "Rank": int(item["position"]) if item.get("position") is not None else pd.NA,
                "Result": result_val,
                "Wind": item.get("wind"),
                "Name": name,
                "Nation": athlete.get("nationalityCode") or item.get("nationalityCode") or "",
                "RawVenue": raw_venue,
                "Date": pd.to_datetime(iso_date, format="%Y-%m-%d", errors="coerce"),
                "YOB": yob,
                "WorldathleticsId": wa_id,
                "RawEnvironment": item.get("environment"),
            }
        )

    if not rows:
        return None

    df = pd.DataFrame(rows)

    is_technical = (discipline_type in TECHNICAL_TYPES) or (discipline in TECHNICAL_SLUGS)
    if rerank or df["Rank"].isna().any():
        scores = df["Result"].apply(performance_to_score)
        df["_score"] = scores
        df = df.sort_values("_score", ascending=not is_technical).reset_index(drop=True)
        df["Rank"] = (
            df["_score"]
            .rank(method="min", ascending=not is_technical)
            .astype(int)
        )
        df = df.drop(columns=["_score"])
    else:
        df["Rank"] = df["Rank"].astype(int)

    df["Wind"] = pd.to_numeric(df["Wind"], errors="coerce")
    if df["Wind"].isna().all():
        df = df.drop(columns=["Wind"])

    df["Discipline"] = discipline
    df["Age Category"] = age_category
    if sex == "mixed":
        df["Sex"] = "Mixed"
    elif sex == "men":
        df["Sex"] = "Male"
    else:
        df["Sex"] = "Female"

    if region_type == "countries":
        df["Record Type"] = "NL"
    elif region_type == "area":
        df["Record Type"] = "AL"
    elif region_type == "world":
        df["Record Type"] = "WL"

    if df["YOB"].notna().any():
        df["YOB"] = df["YOB"].astype("Int64")
    else:
        df = df.drop(columns=["YOB"])

    if region is not None:
        df["Region"] = region

    df[["Venue Country", "Venue City", "Stadium"]] = df["RawVenue"].apply(parse_venue)
    df["Environment"] = df.apply(
        lambda r: "Indoor"
        if "(i)" in r["RawVenue"] or str(r["RawEnvironment"]).lower() == "indoor"
        else "Outdoor",
        axis=1,
    )

    df["Venue"] = df["RawVenue"].apply(lambda x: x.split(" (", 1)[0].split(", ", 1)[0].strip())
    df["WorldathleticsId"] = df["WorldathleticsId"].astype("Int64")

    df = df.drop(columns=["RawVenue", "RawEnvironment"], errors="ignore")
    return df


def get_url_params(ageCategory, regionType, region, limitByCountry):
    url_params = f"?regionType={regionType}&ageCategory={ageCategory}"
    if region and " " in region and regionType != "world":
        region = urllib.parse.quote(region)
    if region is not None and regionType != "world":
        url_params += f"&region={region}"
    if limitByCountry is not None:
        url_params += f"&maxResultsByCountry={limitByCountry}"
    return url_params


def get_url(type, discipline, sex, ageCategory, year, regionType, region, limitByCountry=None):
    params = {
        "year": str(year),
        "gender": sex,
        "discipline": discipline,
        "ageCategory": ageCategory,
        "regionType": regionType,
    }
    if region is not None and regionType != "world":
        params["region"] = region
    if limitByCountry is not None:
        params["limitByCountry"] = str(limitByCountry)
    return f"{TOP_LISTS_URL}?{urllib.parse.urlencode(params)}"


def download_top_list(
    discipline_type,
    discipline,
    sex,
    ageCategory,
    year,
    regionType="world",
    region=None,
    limitByCountry=None,
    session=None,
    context=None,
):
    own_session = session is None
    if own_session:
        session = requests.Session()

    try:
        if context is None:
            context = get_top_lists_context(session=session)
        discipline_ids = resolve_discipline_ids(discipline, sex, context=context)
        if not discipline_ids:
            return None

        area_scope, region_code = resolve_region(regionType, region, context=context)
        action_id = context["action_id"]

        combined_results = []
        queried_multiple = len(discipline_ids) > 1
        for did in discipline_ids:
            results = fetch_discipline_results(
                session=session,
                action_id=action_id,
                discipline_id=did,
                year=year,
                age_category=ageCategory,
                area_scope=area_scope,
                region_code=region_code,
                limit_by_country=limitByCountry,
            )
            if results:
                combined_results.extend(results)

        return build_dataframe(
            raw_results=combined_results,
            discipline=discipline,
            sex=sex,
            region_type=regionType,
            region=region,
            age_category=ageCategory,
            discipline_type=discipline_type,
            rerank=queried_multiple,
        )
    finally:
        if own_session:
            session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--type",
        help="Type of discipline",
        choices=[
            "sprints",
            "middlelong",
            "jumps",
            "throws",
            "road-running",
            "race-walks",
            "hurdles",
            "relays",
            "combined-events",
        ],
        required=True,
    )
    parser.add_argument("--discipline", help="Discipline", required=True)
    parser.add_argument("--sex", choices=["women", "men", "mixed"], required=True)
    parser.add_argument(
        "--ageCategory", choices=["u18", "u20", "senior", "all"], required=True
    )
    parser.add_argument("--year", help="Year", required=True)
    parser.add_argument(
        "--regionType", choices=["world", "area", "countries"], default="world"
    )
    parser.add_argument("--region", help="Region", required=False)
    parser.add_argument("--output", help="Output file", required=False)
    parser.add_argument(
        "--limitByCountry",
        help="Limit by country",
        required=False,
        choices=[1, 2, 3, 4, 5],
        type=int,
    )

    args = parser.parse_args()

    if args.regionType in ["area", "countries"] and args.region is None:
        parser.error(
            "--region is required when --regionType is 'area' or 'countries'"
        )

    url = get_url(
        args.type,
        args.discipline,
        args.sex,
        args.ageCategory,
        args.year,
        args.regionType,
        args.region,
        args.limitByCountry,
    )
    print(url)

    try:
        df = download_top_list(
            discipline_type=args.type,
            discipline=args.discipline,
            sex=args.sex,
            ageCategory=args.ageCategory,
            year=args.year,
            regionType=args.regionType,
            region=args.region,
            limitByCountry=args.limitByCountry,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    if df is None or df.empty:
        print("No data found")
        sys.exit(1)

    if args.output:
        output_dir = os.path.dirname(args.output)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)
        df.to_csv(args.output, index=False)
