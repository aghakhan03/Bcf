
import streamlit as st
import pandas as pd
from io import BytesIO
import re
from difflib import SequenceMatcher

st.set_page_config(page_title="Branch Code Finder — Developed by Agha Hussain", page_icon="🏦", layout="centered")
st.title("🏦 Branch Code Finder — Developed by Agha Hussain (v3)")
st.write("Advanced edition: add custom priority rules, alias mappings, and choose matching order. The app fills Bank Code & Branch Code and keeps Bank Branch text unchanged.")

# Default city list (Pakistan common cities)
DEFAULT_CITIES = [
    'karachi','lahore','islamabad','rawalpindi','faisalabad','peshawar','quetta','multan','gujranwala',
    'hyderabad','sialkot','sukkur','bahawalpur','sargodha','okara','bahawalnagar','nawabshah','mirpurkhas'
]

def normalize(s):
    if pd.isna(s):
        return ""
    s = str(s).lower()
    s = re.sub(r"[\W_]+", " ", s)  # replace non-alnum with space
    s = re.sub(r"\s+", " ", s).strip()
    return s

def parse_aliases(text):
    """Parse alias lines like 'ABL=Askari Bank' into dict."""
    d = {}
    for line in text.splitlines():
        if '=' in line:
            short, full = line.split('=', 1)
            s = normalize(short)
            f = normalize(full)
            if s and f:
                d[s] = f
    return d

def apply_aliases_to_search(search_norm, aliases):
    """If search contains a short alias, replace it with full bank name for matching."""
    for short, full in aliases.items():
        if short in search_norm.split():
            # replace word occurrences of short with full phrase
            search_norm = re.sub(r'\b' + re.escape(short) + r'\b', full, search_norm)
    return search_norm

def best_match(search_val, bank_df, cities, aliases, rules):
    s_norm_raw = normalize(search_val)
    if not s_norm_raw:
        return None
    s_norm = apply_aliases_to_search(s_norm_raw, aliases)

    # Filter bank_df to only rows that likely belong to same bank if bank name present in search
    # Try to extract bank token (first 2 words) heuristically
    bank_tokens = s_norm.split()[:3]  # first up to 3 tokens
    candidate_mask = pd.Series([True] * len(bank_df))
    # If aliases present, also check for alias words in original search
    # We'll create a stricter candidate set: rows that contain any bank token or alias full name
    candidate_idxs = []
    for idx, val in enumerate(bank_df['_bank_norm']):
        for token in bank_tokens:
            if token and (token in val or val in token):
                candidate_idxs.append(idx)
                break
    # if we found candidates, restrict
    if candidate_idxs:
        candidate_df = bank_df.iloc[candidate_idxs].reset_index(drop=True)
    else:
        candidate_df = bank_df.copy().reset_index(drop=True)

    # Apply rules in order provided
    # rules is a list like ['head office','city','fuzzy']
    # 1) exact normalized match in candidates
    for idx, val in candidate_df['_bank_norm'].items():
        if val == s_norm:
            return candidate_df.index[idx]

    # 2) priority: head office
    if 'head office' in rules or 'head_office' in rules:
        if 'head office' in s_norm or 'headoffice' in s_norm:
            for idx, val in candidate_df['_bank_norm'].items():
                if 'head' in val and 'office' in val:
                    return candidate_df.index[idx]

    # 3) city priority
    if 'city' in rules:
        for city in cities:
            if city in s_norm:
                # find candidate rows containing that city
                for idx, val in candidate_df['_bank_norm'].items():
                    if city in val:
                        return candidate_df.index[idx]

    # 4) contains partial matches (search in bank or bank in search)
    contains_matches = []
    for idx, val in candidate_df['_bank_norm'].items():
        if s_norm in val or val in s_norm:
            contains_matches.append((candidate_df.index[idx], max(len(s_norm), len(val))))
    if contains_matches:
        contains_matches.sort(key=lambda x: x[1], reverse=True)
        return contains_matches[0][0]

    # 5) fuzzy similarity fallback
    best_idx = None
    best_ratio = 0.0
    for idx, val in candidate_df['_bank_norm'].items():
        if not val:
            continue
        ratio = SequenceMatcher(None, s_norm, val).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_idx = candidate_df.index[idx]
    if best_ratio >= 0.55:
        return best_idx

    return None


st.sidebar.header("Matching Options")

use_aliases = st.sidebar.checkbox("Use bank short-name aliases (editable)", True)
alias_text = st.sidebar.text_area("Aliases (one per line, short=full):", value="ABL=Askari Bank\nHBL=Habib Bank\nUBL=United Bank\nMCB=MCB Bank\nBAFL=Bank Alfalah")
aliases = parse_aliases(alias_text) if use_aliases else {}

st.sidebar.markdown("---")
st.sidebar.subheader("Priority Rules Order (top = highest)")
default_rules = ["head office","city","contains","fuzzy"]
rules_text = st.sidebar.text_area("Enter rules in desired order, comma separated. Options: head office, city, contains, fuzzy", value="head office, city, contains, fuzzy")
rules = [r.strip().lower().replace('-', ' ') for r in rules_text.split(',') if r.strip()]

st.sidebar.markdown("---")
st.sidebar.subheader("City list (editable)")
cities_text = st.sidebar.text_area("Comma-separated city list:", value=",".join(DEFAULT_CITIES))
cities = [c.strip().lower() for c in cities_text.split(',') if c.strip()]

st.sidebar.markdown("---")
st.sidebar.subheader("Performance options")
limit_candidates = st.sidebar.checkbox("Limit search to likely same-bank rows first (faster)", True)

st.write("\n")


bank_file = st.file_uploader("Upload Main File (BankBranches.xlsx)", type=["xlsx"])
search_file = st.file_uploader("Upload Search File (search.xlsx)", type=["xlsx"])   

if bank_file and search_file:
    try:
        bank_df = pd.read_excel(bank_file)
        search_df = pd.read_excel(search_file)
    except Exception as e:
        st.error(f"Error reading uploaded files: {e}")
        st.stop()

    # Validate columns
    for col in ['Bank Branch','Bank Code','Branch Code']:
        if col not in bank_df.columns:
            st.error(f"Main file must contain column: {col}")
            st.stop()
    if 'Bank Branch' not in search_df.columns:
        st.error("Search file must contain 'Bank Branch' column.")
        st.stop()

    # Normalize bank_df and create helper column
    bank_df = bank_df.copy()
    bank_df['_bank_norm'] = bank_df['Bank Branch'].apply(normalize)

    # Ensure code columns exist in search_df
    if 'Bank Code' not in search_df.columns:
        search_df['Bank Code'] = None
    if 'Branch Code' not in search_df.columns:
        search_df['Branch Code'] = None

    filled = 0
    # iterate rows
    for i, val in enumerate(search_df['Bank Branch']):
        if pd.isna(val) or str(val).strip() == "":
            continue
        # If both codes already present, skip
        if pd.notna(search_df.at[i, 'Bank Code']) and pd.notna(search_df.at[i, 'Branch Code']):
            continue

        # First optionally narrow candidates by bank tokens (for performance)
        match_idx = None
        if limit_candidates:
            match_idx = best_match(val, bank_df, cities, aliases, rules)
        else:
            # if not limiting, search in whole bank_df
            match_idx = best_match(val, bank_df, cities, aliases, rules)

        if match_idx is not None:
            search_df.at[i, 'Bank Code'] = bank_df.at[match_idx, 'Bank Code']
            search_df.at[i, 'Branch Code'] = bank_df.at[match_idx, 'Branch Code']
            filled += 1

    st.success(f"✅ Filled {filled} rows with Bank Code & Branch Code (text unchanged). End of run.")

    st.subheader("Preview (first 10 rows)")
    st.dataframe(search_df.head(10))

    towrite = BytesIO()
    search_df.to_excel(towrite, index=False, engine='openpyxl')
    towrite.seek(0)
    st.download_button("📥 Download Updated Excel", data=towrite, file_name="search_filled_v3.xlsx", mime="application/vnd.openxmlformats-officedocument-spreadsheetml.sheet")

else:
    st.info("Upload both files to start. Use the sidebar to set aliases, priority order, and city list.")
