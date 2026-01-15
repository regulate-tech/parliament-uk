import streamlit as st
import duckdb
import pandas as pd
import requests
import json
import time
import tomllib
import re
from datetime import datetime, timedelta

# --- 1. CONFIG & DB ---
def load_config():
    with open("config.toml", "rb") as f:
        return tomllib.load(f)

CONFIG = load_config()
DB_PATH = CONFIG["storage"]["database_path"]

class ParliamentDB:
    def __enter__(self):
        self.con = duckdb.connect(DB_PATH)
        return self.con
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.con.close()

def init_db():
    with ParliamentDB() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS parliament_records (
                id BIGINT PRIMARY KEY,
                debate_ext_id VARCHAR,
                house VARCHAR,
                date DATE,
                timecode TIMESTAMP,
                subject VARCHAR,
                content TEXT,
                member_name VARCHAR,
                member_id INTEGER,
                is_checked BOOLEAN DEFAULT FALSE,
                llm_comment TEXT
            )
        """)

# --- 2. LOGIC MODULES ---
def clean_html(raw_html):
    if not raw_html: return ""
    return re.sub('<[^<]+?>', '', raw_html).strip()

class LLMAnalyst:
    def __init__(self, model_cfg):
        self.cfg = model_cfg

    def check_connection(self):
        """Pings Ollama to verify server health and model availability."""
        try:
            # Check server
            base_url = self.cfg["endpoint"]
            resp = requests.get(f"{base_url}/api/tags", timeout=5)
            if resp.status_code != 200:
                return False, "Ollama server is up but returned an error."
            
            # Check model
            models = [m["name"] for m in resp.json().get("models", [])]
            if self.cfg["model_id"] in models or any(self.cfg["model_id"] in m for m in models):
                return True, f"Connected to {self.cfg['model_id']}."
            return False, f"Server up, but model '{self.cfg['model_id']}' not found. Run 'ollama pull {self.cfg['model_id']}'"
        except Exception as e:
            return False, f"Could not connect to Ollama: {str(e)}"

    def query_llm(self, prompt, text, is_json=False):
        clean_text = text.replace("'", "").replace('"', "")[:3000]
        payload = {
            "model": self.cfg["model_id"],
            "messages": [{"role": "user", "content": f"{prompt}\n\nTEXT: {clean_text}"}],
            "stream": False
        }
        if is_json:
            payload["response_format"] = {"type": "json_object"}
        
        url = f"{self.cfg['endpoint']}/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": "Bearer ollama"}
        
        # Valid Runnable Curl
        curl_log = f"curl -X POST {url} -H 'Content-Type: application/json' -d '{json.dumps(payload)}'"
        return url, headers, payload, curl_log

    def verify_with_debug(self, text, query, log):
        prompt = CONFIG["llm"]["default_prompt"].replace("<search_terms>", query)
        url, headers, payload, curl_log = self.query_llm(prompt, text, is_json=True)
        
        log.write(f"📡 **Outbound API Call:**")
        st.code(curl_log, language="bash")
        
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=120)
            raw_content = resp.json()['choices'][0]['message']['content']
            log.write(f"📥 **Inbound Response:**")
            st.code(raw_content, language="json")
            return json.loads(raw_content)
        except Exception as e:
            log.error(f"❌ AI Error: {str(e)}")
            return {"recommended": False, "comment": "Error parsing result."}

    def summarize(self, records_text, query):
        prompt = CONFIG["llm"]["summary_prompt"].replace("<search_terms>", query)
        url, headers, payload, _ = self.query_llm(prompt, records_text, is_json=False)
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=300)
            return resp.json()['choices'][0]['message']['content']
        except Exception as e:
            return f"Summary Error: {str(e)}"

# --- 3. INGESTION ENGINE ---
def fetch_hansard_deep(start_str, end_str, status):
    search_url = "https://hansard-api.parliament.uk/search/debates.json"
    headers = {"Accept": "application/json"}
    params = {"queryParameters.startDate": start_str, "queryParameters.endDate": end_str}
    
    try:
        r = requests.get(search_url, params=params, headers=headers, timeout=15)
        if r.status_code != 200: return []
        results = r.json().get("Results", [])
        all_contributions = []
        for d_meta in results:
            d_ext_id = d_meta.get("DebateSectionExtId")
            if not d_ext_id: continue
            
            # The exact verified path: /debates/debate/ID.json
            ret_url = f"https://hansard-api.parliament.uk/debates/debate/{d_ext_id}.json"
            status.write(f"📡 **Deep Fetching:** {d_meta.get('Title')}")
            
            try:
                r_text = requests.get(ret_url, headers=headers, timeout=15)
                if r_text.status_code == 200:
                    data = r_text.json()
                    ov, items = data.get("Overview", {}), data.get("Items", [])
                    for item in items:
                        if item.get("ItemType") == "Contribution":
                            all_contributions.append({
                                "id": item.get("ItemId"), 
                                "debate_ext_id": d_ext_id,
                                "house": ov.get("House"), 
                                "date": ov.get("Date"),
                                "timecode": item.get("Timecode") or ov.get("Date"),
                                "subject": ov.get("Title"), 
                                "content": clean_html(item.get("Value")),
                                "member_name": item.get("AttributedTo"), 
                                "member_id": item.get("MemberId")
                            })
            except Exception: pass
        return all_contributions
    except Exception as e:
        status.write(f"❌ Error: {e}"); return []

# --- 4. MAIN INTERFACE ---
st.set_page_config(page_title="Parliament Intelligence", layout="wide", page_icon="🏛️")
init_db()

# Load Dates from Config
default_s = datetime.strptime(CONFIG["scraping"]["default_start_date"], "%Y-%m-%d")
default_e = datetime.strptime(CONFIG["scraping"]["default_end_date"], "%Y-%m-%d")

st.title("🏛️ Parliamentary Intelligence Suite")
t1, t2, t3 = st.tabs(["📥 Ingestion", "🔍 Search & AI Verify", "🗄️ Database Explorer"])

with t1:
    st.header("Stage 1: Data Collection")
    c1, c2 = st.columns(2)
    with c1:
        s_date = st.date_input("Start Date", default_s)
        e_date = st.date_input("End Date", default_e)
        if st.button("🚀 Start Deep Sync", type="primary"):
            with st.status("🏗️ Ingesting Hansard...", expanded=True) as status:
                data = fetch_hansard_deep(s_date.strftime("%Y-%m-%d"), e_date.strftime("%Y-%m-%d"), status)
                if data:
                    with ParliamentDB() as con:
                        for entry in data:
                            con.execute("INSERT OR IGNORE INTO parliament_records VALUES (?,?,?,?,?,?,?,?,?,?,?)", 
                                       (entry['id'], entry['debate_ext_id'], entry['house'], entry['date'], entry['timecode'], 
                                        entry['subject'], entry['content'], entry['member_name'], entry['member_id'], False, ""))
                    status.update(label="✅ Ingestion Complete!", state="complete")

with t2:
    st.header("Stage 3 & 4: Intelligence Search")
    
    with ParliamentDB() as con:
        m_list = con.execute("SELECT DISTINCT member_name FROM parliament_records ORDER BY member_name").df()['member_name'].tolist()

    c1, c2, c3 = st.columns([2, 1, 1])
    with c1: subject_q = st.text_input("Keywords:")
    with c2: member_q = st.selectbox("Member:", ["All Members"] + m_list)
    with c3:
        model_opts = {m["name"]: m for m in CONFIG["llm"]["models"]}
        active_model_name = st.selectbox("LLM Brain:", list(model_opts.keys()))
        analyst = LLMAnalyst(model_opts[active_model_name])
        
        # --- HEARTBEAT CHECK ---
        if st.button("💓 Heartbeat Check"):
            is_ok, msg = analyst.check_connection()
            if is_ok: st.success(msg)
            else: st.error(msg)

    # Search Logic
    base_q = "SELECT id, house, date, subject, member_name, content, is_checked, llm_comment FROM parliament_records WHERE 1=1"
    params = []
    if subject_q:
        base_q += " AND (content ILIKE ? OR subject ILIKE ?)"
        params.extend([f"%{subject_q}%", f"%{subject_q}%"])
    if member_q != "All Members":
        base_q += " AND member_name = ?"
        params.append(member_q)
    base_q += " ORDER BY timecode DESC LIMIT 100"

    if subject_q or member_q != "All Members":
        with ParliamentDB() as con: res_df = con.execute(base_q, params).df()

        if not res_df.empty:
            st.write(f"**{len(res_df)} records found.**")
            btn_col1, btn_col2 = st.columns(2)
            
            if btn_col1.button("🤖 AI Verify These Records"):
                prog = st.progress(0); stat_t = st.empty()
                with st.status("🧠 AI Analysis Terminal", expanded=True) as log:
                    for idx, row in res_df.iterrows():
                        prog.progress((idx + 1) / len(res_df))
                        stat_t.write(f"📊 **Processing {idx+1}/{len(res_df)}** ({row['member_name']})")
                        check = analyst.verify_with_debug(row['content'], subject_q or "Inquiry", log)
                        with ParliamentDB() as con:
                            con.execute("UPDATE parliament_records SET is_checked=?, llm_comment=? WHERE id=?", 
                                       (check.get("recommended", False), check.get("comment", ""), row['id']))
                    log.update(label="✅ Analysis Finished", state="complete")
                st.rerun()

            if btn_col2.button("✍️ Generate AI Summary"):
                full_context = "\n\n".join([f"MP: {r['member_name']}\nText: {r['content']}" for _, r in res_df.iterrows()])
                with st.spinner("Analyzing collection..."):
                    summary = analyst.summarize(full_context, subject_q or "the selected records")
                st.info(summary)

            st.data_editor(res_df, use_container_width=True, hide_index=True)

with t3:
    st.header("Stage 2: Database Explorer")
    with ParliamentDB() as con:
        total = con.execute("SELECT COUNT(*) FROM parliament_records").fetchone()[0]
        st.metric("Total Records Stored", total)
        if total > 0:
            st.dataframe(con.execute("SELECT * FROM parliament_records ORDER BY timecode DESC LIMIT 200").df(), use_container_width=True)