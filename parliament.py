import streamlit as st
import duckdb
import pandas as pd
import requests
import json
import time
import tomllib
import re
import os
import math
from requests.exceptions import ReadTimeout, ConnectionError, RequestException
from datetime import datetime, date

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
        con.execute("INSTALL fts; LOAD fts;")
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

def refresh_fts_index(con):
    con.execute("PRAGMA create_fts_index('parliament_records', 'id', 'subject', 'content', overwrite=1);")

# --- 2. LOGIC MODULES ---
def clean_html(raw_html):
    if not raw_html: return ""
    return re.sub('<[^<]+?>', '', raw_html).strip()

class LLMAnalyst:
    def __init__(self, model_cfg):
        self.cfg = model_cfg
        self.provider = self.cfg.get("provider", "ollama")
        self.threads = CONFIG["llm"].get("num_thread", 2)
        self.ctx = CONFIG["llm"].get("num_ctx", 4096)
        self.verbose = CONFIG["llm"].get("debug_mode", False)
        
        self.api_key = None
        if self.provider == "gemini":
            env_var_name = self.cfg.get("api_key_env_var")
            if env_var_name:
                self.api_key = os.getenv(env_var_name)

    def check_connection(self):
        try:
            if self.provider == "gemini":
                if not self.api_key:
                    return False, f"Missing API Key. Set env var: {self.cfg.get('api_key_env_var')}"
                url = f"{self.cfg['endpoint']}/{self.cfg['model_id']}?key={self.api_key}"
                resp = requests.get(url, timeout=5)
                if resp.status_code == 200:
                    return True, f"Connected to Google Gemini ({self.cfg['model_id']})"
                return False, f"Gemini Error {resp.status_code}: {resp.text}"
            else:
                base_url = self.cfg["endpoint"]
                resp = requests.get(f"{base_url}/api/tags", timeout=5)
                if resp.status_code != 200:
                    return False, "Ollama server is up but returned an error."
                models = [m["name"] for m in resp.json().get("models", [])]
                if self.cfg["model_id"] in models or any(self.cfg["model_id"] in m for m in models):
                    return True, f"Connected to {self.cfg['model_id']} (Threads: {self.threads})"
                return False, f"Server up, but model '{self.cfg['model_id']}' not found. Run 'ollama pull {self.cfg['model_id']}'"
        except Exception as e:
            return False, f"Connection Error: {str(e)}"

    def query_llm(self, prompt, text, is_json=False):
        clean_text = text.replace("'", "").replace('"', "")[:self.ctx]
        full_prompt = f"{prompt}\n\nTEXT: {clean_text}"

        if self.provider == "gemini":
            current_key = self.api_key if self.api_key else "YOUR_API_KEY_HERE"
            url = f"{self.cfg['endpoint']}/{self.cfg['model_id']}:generateContent?key={current_key}"
            headers = {"Content-Type": "application/json"}
            payload = {
                "contents": [{"parts": [{"text": full_prompt}]}],
                "generationConfig": {}
            }
            if is_json:
                payload["generationConfig"]["response_mime_type"] = "application/json"
            
            display_url = url.replace(current_key, "HIDDEN_KEY") if current_key != "YOUR_API_KEY_HERE" else url
            curl_log = f"curl -X POST '{display_url}' -H 'Content-Type: application/json' -d '{json.dumps(payload)}'"
            return url, headers, payload, curl_log
        else:
            payload = {
                "model": self.cfg["model_id"],
                "messages": [{"role": "user", "content": full_prompt}],
                "stream": False,
                "options": {"num_thread": self.threads, "num_ctx": self.ctx}
            }
            if is_json:
                payload["format"] = "json"
            url = f"{self.cfg['endpoint']}/api/chat"
            headers = {"Content-Type": "application/json"}
            curl_log = f"curl -X POST {url} -H 'Content-Type: application/json' -d '{json.dumps(payload)}'"
            return url, headers, payload, curl_log

    def parse_response(self, resp_json):
        try:
            if self.provider == "gemini":
                return resp_json['candidates'][0]['content']['parts'][0]['text']
            else:
                return resp_json['message']['content']
        except Exception:
            return None

    def verify_with_debug(self, text, query, log_container):
        prompt = CONFIG["llm"]["default_prompt"].replace("<search_terms>", query)
        url, headers, payload, curl_log = self.query_llm(prompt, text, is_json=True)
        
        if self.verbose and log_container:
            log_container.write(f"📡 **Outbound API Call ({self.provider.upper()}):**")
            log_container.code(curl_log, language="bash")

        if self.provider == "gemini" and not self.api_key:
             return {"recommended": False, "comment": "STOP: Missing API Key (See curl above)"}
        
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=120)
            
            if resp.status_code == 429:
                msg = "⛔ Gemini Quota Exceeded. Please switch to a local Ollama model."
                if self.verbose and log_container: log_container.error(msg)
                return {"recommended": False, "comment": msg}
            
            if resp.status_code != 200:
                msg = f"API Error {resp.status_code}"
                if self.verbose and log_container: log_container.error(f"{msg}: {resp.text}")
                return {"recommended": False, "comment": msg}

            raw_content = self.parse_response(resp.json())
            
            if self.verbose and log_container:
                log_container.write(f"📥 **Inbound Response:**")
                log_container.code(raw_content, language="json")
            
            if not raw_content: return {"recommended": False, "comment": "Empty response."}
            return json.loads(raw_content)
        except Exception as e:
            if self.verbose and log_container: log_container.error(f"❌ Analysis Error: {str(e)}")
            return {"recommended": False, "comment": "Error parsing result."}

    def summarize(self, records_text, query, custom_prompt=None):
        # Allow overriding the default summary prompt
        base_prompt = custom_prompt if custom_prompt else CONFIG["llm"]["summary_prompt"]
        prompt = base_prompt.replace("<search_terms>", query)
        
        url, headers, payload, _ = self.query_llm(prompt, records_text, is_json=False)
        
        if self.provider == "gemini" and not self.api_key:
            return "Error: Missing API Key"

        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=300)
            if resp.status_code == 429:
                return "⛔ Gemini Quota Exceeded. Please switch to a local Ollama model."
            if resp.status_code != 200: return f"Error {resp.status_code}: {resp.text}"
            return self.parse_response(resp.json()) or "No content returned."
        except Exception as e:
            return f"Summary Error: {str(e)}"

# --- 3. INGESTION ENGINE ---
def fetch_hansard_deep(start_str, end_str, status):
    search_url = "https://hansard-api.parliament.uk/search/debates.json"
    headers = {"Accept": "application/json"}
    
    all_contributions = []
    skip = 0
    take = 20
    
    while True:
        params = {
            "queryParameters.startDate": start_str, 
            "queryParameters.endDate": end_str,
            "queryParameters.skip": skip,
            "queryParameters.take": take
        }
        
        try:
            status.write(f"📡 **Scanning Index...** (Batch starting at {skip})")
            r = requests.get(search_url, params=params, headers=headers, timeout=15)
            
            if r.status_code != 200:
                status.write(f"⚠️ API Error: {r.status_code}. Saving progress.")
                break
            
            results = r.json().get("Results", [])
            if not results:
                status.write("✅ End of index reached.")
                break
                
            for d_meta in results:
                d_ext_id = d_meta.get("DebateSectionExtId")
                if not d_ext_id: continue
                
                ret_url = f"https://hansard-api.parliament.uk/debates/debate/{d_ext_id}.json"
                status.write(f"  ↳ 📥 **Fetching content:** {d_meta.get('Title')}")
                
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
                    time.sleep(0.1)
                except Exception: pass
            
            skip += take

        except (ReadTimeout, ConnectionError) as e:
            status.warning(f"⚠️ **Network Timeout:** Connection dropped. Stopping safely to save {len(all_contributions)} records.")
            break
        except Exception as e:
            status.error(f"❌ Unexpected Error: {e}. Stopping safely.")
            break
            
    return all_contributions

# --- 4. MAIN INTERFACE ---
st.set_page_config(page_title="Parliament Intelligence", layout="wide", page_icon="🏛️")
init_db()

# --- SESSION STATE MANAGEMENT ---
if "processing_active" not in st.session_state:
    st.session_state.processing_active = False
if "cached_search_df" not in st.session_state:
    st.session_state.cached_search_df = None
if "last_query_hash" not in st.session_state:
    st.session_state.last_query_hash = ""

default_s = datetime.strptime(CONFIG["scraping"]["default_start_date"], "%Y-%m-%d")
default_e = datetime.strptime(CONFIG["scraping"]["default_end_date"], "%Y-%m-%d")
debug_mode_config = CONFIG["llm"].get("debug_mode", False)

st.title("🏛️ Parliamentary Intelligence Suite")
t1, t2, t3, t4 = st.tabs(["📥 Ingestion", "🔍 Search & AI Verify", "👥 Member Insights", "🗄️ Database Explorer"])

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
                        status.write("📚 **Building Search Index (FTS)...**")
                        refresh_fts_index(con)
                    status.update(label=f"✅ Done! Saved {len(data)} records.", state="complete")
                    st.session_state.cached_search_df = None
    
    with c2:
        st.subheader("Maintenance Tools")
        with st.expander("🛠️ Index Utilities", expanded=True):
            st.info("If ingestion failed halfway, the search index might be incomplete.")
            if st.button("🔄 Rebuild Search Index (FTS)"):
                with ParliamentDB() as con:
                    with st.spinner("Rebuilding Full-Text Search Index..."):
                        refresh_fts_index(con)
                st.success("Index rebuilt successfully!")
        
        st.write("") 
        with st.expander("⚠️ Danger Zone", expanded=False):
            st.warning("This will delete all downloaded records.")
            if st.button("🗑️ Clear Database", type="secondary"):
                with ParliamentDB() as con:
                    con.execute("DELETE FROM parliament_records")
                    refresh_fts_index(con)
                st.session_state.cached_search_df = None
                st.success("Database cleared!")
                time.sleep(1)
                st.rerun()

with t2:
    st.header("Stage 3 & 4: Intelligence Search")
    
    with ParliamentDB() as con:
        try:
            m_list = con.execute("SELECT DISTINCT member_name FROM parliament_records ORDER BY member_name").df()['member_name'].tolist()
            min_date_res = con.execute("SELECT MIN(date) FROM parliament_records").fetchone()[0]
            db_min_date = min_date_res if min_date_res else date(2000, 1, 1)
        except Exception:
            m_list = []; db_min_date = date(2000, 1, 1)

    c1, c2, c3, c4 = st.columns([1.5, 1.5, 1, 1])
    with c1: subject_q = st.text_input("Keywords (FTS):")
    with c2: member_q = st.selectbox("Member:", ["All Members"] + m_list)
    with c3: search_from = st.date_input("Date From:", db_min_date)
    with c4: search_to = st.date_input("Date To:", date.today())

    c_h, c_f1, c_f2 = st.columns([2, 1.5, 2])
    with c_h: 
        house_q = st.radio("House:", ["Both", "Commons", "Lords"], horizontal=True)
    with c_f1:
        verified_filter = st.selectbox("Status:", ["All", "Verified Only", "Not Verified"])
    with c_f2:
        comment_q = st.text_input("Search Comments:", placeholder="e.g. 'irrelevant'")

    st.divider()
    model_opts = {m["name"]: m for m in CONFIG["llm"]["models"]}
    c_llm_1, c_llm_2 = st.columns([3, 1])
    with c_llm_1:
        active_model_name = st.selectbox("LLM Brain:", list(model_opts.keys()))
        analyst = LLMAnalyst(model_opts[active_model_name])
    with c_llm_2:
        st.write("")
        if st.button("💓 Heartbeat"):
            is_ok, msg = analyst.check_connection()
            if is_ok: st.success(msg)
            else: st.error(msg)
    
    # --- QUERY LOGIC ---
    current_query_hash = f"{subject_q}|{member_q}|{search_from}|{search_to}|{house_q}|{verified_filter}|{comment_q}"
    
    if current_query_hash != st.session_state.last_query_hash:
        st.session_state.last_query_hash = current_query_hash
        
        params = []
        if subject_q:
            base_q = """
                SELECT t.id, t.house, t.date, t.subject, t.member_name, t.content, t.is_checked, t.llm_comment,
                       fts_main_parliament_records.match_bm25(t.id, ?) AS score
                FROM parliament_records t
                WHERE fts_main_parliament_records.match_bm25(t.id, ?) IS NOT NULL
            """
            params.extend([subject_q, subject_q])
            order_clause = " ORDER BY score DESC"
        else:
            base_q = "SELECT *, 0 as score FROM parliament_records t WHERE 1=1"
            order_clause = " ORDER BY timecode DESC"

        if member_q != "All Members":
            base_q += " AND t.member_name = ?"
            params.append(member_q)
        base_q += " AND t.date BETWEEN ? AND ?"
        params.extend([search_from, search_to])
        if house_q == "Commons": base_q += " AND t.house = 'Commons'"
        elif house_q == "Lords": base_q += " AND t.house = 'Lords'"
        
        if verified_filter == "Verified Only":
            base_q += " AND t.is_checked = TRUE"
        elif verified_filter == "Not Verified":
            base_q += " AND t.is_checked = FALSE"
            
        if comment_q:
            base_q += " AND t.llm_comment ILIKE ?"
            params.append(f"%{comment_q}%")
            
        base_q += f"{order_clause} LIMIT 100"

        with ParliamentDB() as con: 
            try:
                df_res = con.execute(base_q, params).df()
                if not df_res.empty:
                    df_res.insert(0, "Select", False)
                st.session_state.cached_search_df = df_res
            except duckdb.CatalogException:
                st.error("Index Error. Rebuild Index in 'Ingestion' tab.")
                st.session_state.cached_search_df = pd.DataFrame()

    res_df = st.session_state.cached_search_df
    
    if res_df is not None and not res_df.empty:
        st.write(f"**{len(res_df)} records found.**")
        
        edited_df = st.data_editor(
            res_df,
            width="stretch", 
            hide_index=True,
            column_config={"Select": st.column_config.CheckboxColumn(required=True)},
            key="results_editor" 
        )
        
        # LOGIC: Check selected rows
        selected_subset = edited_df[edited_df["Select"] == True]
        
        # If selection exists, use it. If not, use everything.
        if not selected_subset.empty:
            process_df = selected_subset
            btn_label = f"🤖 AI Verify Selected ({len(selected_subset)})"
            sum_label = f"✍️ Standard Summary ({len(selected_subset)})"
            kid_label = f"👶 Alternative Summary ({len(selected_subset)})"
        else:
            process_df = edited_df
            btn_label = f"🤖 AI Verify All ({len(edited_df)})"
            sum_label = f"✍️ Standard Summary (All)"
            kid_label = f"👶 Alternative Summary (All)"

        # --- ACTION BUTTONS ---
        btn_col1, btn_col2, btn_col3, btn_col4 = st.columns([1.5, 1.5, 1.5, 1])
        
        # Button 1: Verify
        if btn_col1.button(btn_label):
            st.session_state.processing_active = True
            st.session_state.target_ids = process_df['id'].tolist()
        
        # Button 2: Standard Summary
        if btn_col2.button(sum_label):
            full_context = "\n\n".join([f"MP: {r['member_name']}\nText: {r['content']}" for _, r in process_df.iterrows()])
            with st.spinner("Analyzing collection..."):
                summary = analyst.summarize(full_context, subject_q or "the selected records")
            st.info(summary)

        # Button 3: Alternative Summary
        if btn_col3.button(kid_label):
            full_context = "\n\n".join([f"MP: {r['member_name']}\nText: {r['content']}" for _, r in process_df.iterrows()])
            with st.spinner("Translating for a different audience..."):
                summary = analyst.summarize(full_context, subject_q or "the selected records", custom_prompt=CONFIG["llm"]["simple_summary_prompt"])
            st.success(summary)

        # Button 4: Clear Data
        if btn_col4.button("🧹 Clear AI Data"):
            id_list = edited_df['id'].tolist()
            if id_list:
                id_tuple = tuple(id_list) if len(id_list) > 1 else f"({id_list[0]})"
                with ParliamentDB() as con:
                    con.execute(f"UPDATE parliament_records SET is_checked=FALSE, llm_comment=NULL WHERE id IN {id_tuple}")
                st.session_state.last_query_hash = "invalidate"
                st.success("Cleared.")
                time.sleep(0.5)
                st.rerun()

        if st.session_state.processing_active:
            target_ids = st.session_state.get('target_ids', [])
            target_df = res_df[res_df['id'].isin(target_ids)]
            
            log_container = st.container()
            
            if debug_mode_config:
                st.info("🛠️ **Debug Mode** - Processing paused after completion.")
                if st.button("❌ Close Debug", key="close_top"):
                    st.session_state.processing_active = False
                    st.rerun()

                prog = log_container.progress(0)
                stat_t = log_container.empty()
                
                with log_container.status("🧠 AI Analysis Terminal", expanded=True) as log:
                    for i, (idx, row) in enumerate(target_df.iterrows()):
                        prog.progress((i + 1) / len(target_df))
                        stat_t.write(f"📊 **Processing {i+1}/{len(target_df)}** ({row['member_name']})")
                        
                        check = analyst.verify_with_debug(row['content'], subject_q or "Inquiry", log)
                        current_q = subject_q if subject_q else "General Inquiry"
                        comment_text = check.get("comment", "No comment")
                        append_text = f"Verified for '{current_q}': {comment_text}"
                        
                        with ParliamentDB() as con:
                            con.execute("""
                                UPDATE parliament_records 
                                SET is_checked=?, 
                                    llm_comment = CONCAT_WS('\n\n', llm_comment, ?)
                                WHERE id=?
                            """, (check.get("recommended", False), append_text, row['id']))
                    
                    log.update(label="✅ Finished - Logs Held", state="complete")
                    st.session_state.last_query_hash = "invalidate"
                
                if st.button("❌ Close Debug", key="close_btm"):
                    st.session_state.processing_active = False
                    st.rerun()
                st.stop()
            
            else:
                prog = st.progress(0)
                stat_t = st.empty()
                for i, (idx, row) in enumerate(target_df.iterrows()):
                    prog.progress((i + 1) / len(target_df))
                    stat_t.write(f"⏳ **Processing {i+1}/{len(target_df)}**...")
                    
                    check = analyst.verify_with_debug(row['content'], subject_q or "Inquiry", None)
                    current_q = subject_q if subject_q else "General Inquiry"
                    comment_text = check.get("comment", "No comment")
                    append_text = f"Verified for '{current_q}': {comment_text}"
                    
                    with ParliamentDB() as con:
                        con.execute("""
                            UPDATE parliament_records 
                            SET is_checked=?, 
                            llm_comment = CONCAT_WS('\n\n', llm_comment, ?)
                            WHERE id=?
                        """, (check.get("recommended", False), append_text, row['id']))
                
                st.session_state.processing_active = False
                st.session_state.last_query_hash = "invalidate"
                st.success("✅ Complete!")
                time.sleep(1.5)
                st.rerun()
    else:
        if res_df is not None:
             st.warning("No records found matching these criteria.")

# --- TAB 3: MEMBER INSIGHTS ---
with t3:
    st.header("👥 Member Insights")
    st.markdown("Browse MPs. **Select a row** to drill down into their contributions.")
    
    c1, c2, c3 = st.columns([2, 2, 1])
    with c1: name_filter = st.text_input("Find MP by Name:", placeholder="e.g. Starmer")
    with c2: topic_filter = st.text_input("Find MPs Verified for Topic:", placeholder="e.g. 'Healthcare' or 'AI'")
    
    base_sql = """
        WITH raw_data AS (
            SELECT 
                member_name,
                id,
                is_checked,
                regexp_extract_all(llm_comment, 'Verified for ''([^'']+)''', 1) as topics_list
            FROM parliament_records
        ),
        expanded_topics AS (
            SELECT 
                member_name,
                UNNEST(topics_list) as single_topic
            FROM raw_data
            WHERE is_checked = TRUE
        )
        SELECT 
            t.member_name,
            COUNT(t.id) as total_contributions,
            SUM(CASE WHEN t.is_checked = TRUE THEN 1 ELSE 0 END) as verified_count,
            (
                SELECT STRING_AGG(DISTINCT single_topic, ', ') 
                FROM expanded_topics et 
                WHERE et.member_name = t.member_name
            ) as verification_topics
        FROM parliament_records t
        WHERE 1=1
    """
    
    params = []
    if name_filter:
        base_sql += " AND t.member_name ILIKE ?"
        params.append(f"%{name_filter}%")
    if topic_filter:
        base_sql += " AND t.llm_comment ILIKE ?"
        params.append(f"%{topic_filter}%")
        
    base_sql += " GROUP BY t.member_name ORDER BY t.member_name"
    
    with ParliamentDB() as con:
        count_q = f"SELECT COUNT(*) FROM ({base_sql}) as sub"
        total_rows = con.execute(count_q, params).fetchone()[0]
        
        if total_rows > 0:
            PAGE_SIZE = 20
            total_pages = math.ceil(total_rows / PAGE_SIZE)
            with c3: curr_page = st.number_input("Page:", min_value=1, max_value=total_pages, value=1)
            
            offset = (curr_page - 1) * PAGE_SIZE
            final_sql = f"{base_sql} LIMIT {PAGE_SIZE} OFFSET {offset}"
            df_members = con.execute(final_sql, params).df()
            
            selection = st.dataframe(
                df_members, 
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                column_config={
                    "member_name": "Member of Parliament",
                    "total_contributions": "Total Recs",
                    "verified_count": "Verified Recs",
                    "verification_topics": st.column_config.TextColumn("Verified Topics", width="large")
                }
            )
            
            if selection.selection["rows"]:
                idx = selection.selection["rows"][0]
                selected_mp = df_members.iloc[idx]["member_name"]
                st.divider()
                st.subheader(f"🔎 Deep Dive: {selected_mp}")
                drill_sql = "SELECT id, date, subject, content, is_checked, llm_comment FROM parliament_records WHERE member_name = ? ORDER BY date DESC"
                mp_recs = con.execute(drill_sql, [selected_mp]).df()
                dt1, dt2 = st.tabs([f"📄 All Contributions ({len(mp_recs)})", f"✅ Verified Only ({len(mp_recs[mp_recs['is_checked']==True])})"])
                with dt1: st.dataframe(mp_recs, width="stretch", hide_index=True)
                with dt2:
                    verified_recs = mp_recs[mp_recs['is_checked'] == True]
                    if not verified_recs.empty: st.dataframe(verified_recs, width="stretch", hide_index=True)
                    else: st.info("No verified records found for this member.")
        else:
            st.info("No members found matching those criteria.")

with t4:
    st.header("Stage 2: Database Explorer")
    with ParliamentDB() as con:
        try: total = con.execute("SELECT COUNT(*) FROM parliament_records").fetchone()[0]
        except Exception: total = 0
            
        c_metric, c_page = st.columns([1, 2])
        c_metric.metric("Total Records Stored", total)
        
        if total > 0:
            PAGE_SIZE = 100
            total_pages = math.ceil(total / PAGE_SIZE)
            curr_page = c_page.number_input(f"Page (Total {total_pages})", min_value=1, max_value=total_pages, value=1)
            offset = (curr_page - 1) * PAGE_SIZE
            df = con.execute(f"SELECT * FROM parliament_records ORDER BY timecode DESC LIMIT {PAGE_SIZE} OFFSET {offset}").df()
            st.dataframe(df, width="stretch")