import logging

import pandas as pd
import streamlit as st

import db
import security as sec

log = logging.getLogger(__name__)

st.set_page_config(page_title="โหวต", page_icon="🗳️", layout="centered")


# ---------- ตัวช่วย ----------

def flash(msg, kind="success"):
    st.session_state["_flash"] = (kind, msg)


def show_flash():
    item = st.session_state.pop("_flash", None)
    if item:
        getattr(st, item[0])(item[1])


def minutes(secs):
    return max(1, round(secs / 60))


def login_feedback(status, secs):
    if status == "locked":
        st.error(f"ใส่รหัสผิดหลายครั้ง ลองใหม่ในอีกประมาณ {minutes(secs)} นาที")
    else:
        st.error("รหัสผ่านไม่ถูกต้อง")


# ---------- แท็บโหวต (user) ----------

def voter_tab():
    uid = st.session_state.get("uid")
    user = db.get_user(uid) if uid else None
    if uid and not user:  # user ถูกแอดมินลบไปแล้ว
        st.session_state.pop("uid", None)

    if not user:
        users = db.list_users()
        if not users:
            st.info("ยังไม่มีรายชื่อในระบบ รอแอดมินเพิ่มรายชื่อก่อน")
            return
        names = {u["id"]: u["name"] for u in users}
        with st.form("login_form"):
            sel = st.selectbox(
                "เลือกชื่อของคุณ",
                options=list(names),
                format_func=lambda i: sec.esc(names[i]),
                index=None,
                placeholder="เลือกชื่อ...",
            )
            pw = st.text_input("รหัสผ่าน", type="password")
            go = st.form_submit_button("เข้าสู่ระบบ")
        if go:
            if not sel or not pw:
                st.warning("กรุณาเลือกชื่อและใส่รหัสผ่าน")
            else:
                status, secs = db.check_credential(f"user:{sel}", pw, db.get_pw_hash(sel))
                if status == "ok":
                    st.session_state["uid"] = sel
                    st.rerun()
                login_feedback(status, secs)
        return

    left, right = st.columns([4, 1])
    left.markdown(f"สวัสดี **{sec.esc(user['name'])}**")
    if right.button("ออก", key="user_logout"):
        st.session_state.pop("uid", None)
        st.rerun()

    topics = db.list_topics()
    voted = db.voted_topic_ids(user["id"])
    if not topics:
        st.info("ยังไม่มีหัวข้อให้โหวต")

    for t in topics:
        with st.container(border=True):
            st.subheader(sec.esc(t["title"]))
            if t["id"] in voted:
                st.caption("✓ คุณโหวตหัวข้อนี้แล้ว")
                continue
            opts = {o["id"]: o["text"] for o in t["options"]}
            with st.form(f"vote_{t['id']}"):
                choice = st.radio(
                    "ตัวเลือก",
                    list(opts),
                    format_func=lambda i, o=opts: sec.esc(o[i]),
                    index=None,
                    label_visibility="collapsed",
                )
                sub = st.form_submit_button("ส่งโหวต")
            if sub:
                if choice is None:
                    st.warning("กรุณาเลือก 1 ตัวเลือก")
                elif db.cast_vote(user["id"], t["id"], choice):
                    flash("บันทึกโหวตเรียบร้อย")
                    st.rerun()
                else:
                    st.error("โหวตไม่สำเร็จ (อาจโหวตไปแล้ว หรือหัวข้อถูกลบ)")

    st.divider()
    with st.expander("ขอเปลี่ยนชื่อ"):
        req = db.get_user_request(user["id"])
        if req:
            st.info(f"มีคำขอเปลี่ยนเป็น “{sec.esc(req['new_name'])}” รอแอดมินอนุมัติ")
        else:
            with st.form("rename_form", clear_on_submit=True):
                new = st.text_input("ชื่อใหม่", max_chars=50)
                sub = st.form_submit_button("ส่งคำขอ")
            if sub:
                try:
                    name = sec.clean_name(new)
                except sec.ValidationError as e:
                    st.error(str(e))
                else:
                    result = db.create_name_request(user["id"], name)
                    if result == "ok":
                        flash("ส่งคำขอแล้ว รอแอดมินอนุมัติ")
                        st.rerun()
                    elif result == "taken":
                        st.error("ชื่อนี้มีคนใช้แล้ว")
                    else:
                        st.error("มีคำขอที่รออนุมัติอยู่แล้ว")


# ---------- แท็บแอดมิน ----------

def admin_topics():
    with st.form("new_topic", clear_on_submit=True):
        title = st.text_input("หัวข้อโหวตใหม่", max_chars=200)
        options = st.text_area("ตัวเลือก (บรรทัดละ 1 ตัวเลือก, 2-10 ตัวเลือก)")
        sub = st.form_submit_button("สร้างหัวข้อ")
    if sub:
        try:
            db.create_topic(sec.clean_title(title), sec.clean_options(options))
        except sec.ValidationError as e:
            st.error(str(e))
        else:
            flash("สร้างหัวข้อแล้ว")
            st.rerun()

    topics = db.list_topics()
    results = db.all_results()
    if not topics:
        st.caption("ยังไม่มีหัวข้อ")
    for t in topics:
        rows = results.get(t["id"], [])
        total = sum(v for _, v in rows)
        with st.expander(f"{sec.esc(t['title'])} · {total} โหวต"):
            if rows:
                df = pd.DataFrame({"โหวต": [v for _, v in rows]}, index=[x for x, _ in rows])
                st.bar_chart(df)
            sure = st.checkbox("ยืนยันลบหัวข้อนี้ (ผลโหวตจะถูกลบด้วย)", key=f"cf_t_{t['id']}")
            if st.button("ลบหัวข้อ", key=f"del_t_{t['id']}", disabled=not sure):
                db.delete_topic(t["id"])
                flash("ลบหัวข้อแล้ว")
                st.rerun()


def admin_users():
    with st.form("new_user", clear_on_submit=True):
        name = st.text_input("ชื่อ", max_chars=50)
        pw = st.text_input("รหัสผ่านของคนนี้", type="password")
        sub = st.form_submit_button("เพิ่มรายชื่อ")
    if sub:
        try:
            db.create_user(sec.clean_name(name), sec.clean_password(pw))
        except sec.ValidationError as e:
            st.error(str(e))
        except db.DuplicateNameError:
            st.error("ชื่อนี้มีอยู่แล้ว")
        else:
            flash("เพิ่มรายชื่อแล้ว")
            st.rerun()

    users = db.list_users()
    if not users:
        st.caption("ยังไม่มีรายชื่อ")
    for u in users:
        with st.expander(sec.esc(u["name"])):
            with st.form(f"rn_{u['id']}"):
                new = st.text_input("ชื่อ", value=u["name"], max_chars=50)
                s1 = st.form_submit_button("บันทึกชื่อ")
            if s1:
                try:
                    db.rename_user(u["id"], sec.clean_name(new))
                except sec.ValidationError as e:
                    st.error(str(e))
                except db.DuplicateNameError:
                    st.error("ชื่อนี้มีอยู่แล้ว")
                else:
                    flash("แก้ไขชื่อแล้ว")
                    st.rerun()

            with st.form(f"pw_{u['id']}", clear_on_submit=True):
                new_pw = st.text_input("ตั้งรหัสผ่านใหม่", type="password")
                s2 = st.form_submit_button("เปลี่ยนรหัสผ่าน")
            if s2:
                try:
                    db.set_password(u["id"], sec.clean_password(new_pw))
                except sec.ValidationError as e:
                    st.error(str(e))
                else:
                    flash("เปลี่ยนรหัสผ่านแล้ว")
                    st.rerun()

            sure = st.checkbox("ยืนยันลบ (โหวตของคนนี้จะถูกลบด้วย)", key=f"cf_u_{u['id']}")
            if st.button("ลบรายชื่อ", key=f"del_u_{u['id']}", disabled=not sure):
                db.delete_user(u["id"])
                flash("ลบรายชื่อแล้ว")
                st.rerun()


def admin_requests():
    reqs = db.list_requests()
    if not reqs:
        st.caption("ไม่มีคำขอที่รออนุมัติ")
    for r in reqs:
        with st.container(border=True):
            st.markdown(f"{sec.esc(r['old_name'])} → **{sec.esc(r['new_name'])}**")
            c1, c2 = st.columns(2)
            if c1.button("อนุมัติ", key=f"ok_{r['id']}"):
                try:
                    db.approve_request(r["id"])
                    flash("อนุมัติแล้ว")
                except db.DuplicateNameError:
                    flash("อนุมัติไม่ได้: ชื่อนี้มีคนใช้แล้ว", "error")
                st.rerun()
            if c2.button("ปฏิเสธ", key=f"no_{r['id']}"):
                db.reject_request(r["id"])
                flash("ปฏิเสธคำขอแล้ว")
                st.rerun()


def admin_tab():
    admin_id = st.secrets.get("ADMIN_ID")
    admin_pw = st.secrets.get("ADMIN_PASSWORD")
    if not admin_id or not admin_pw:
        st.warning("ยังไม่ได้ตั้งค่า ADMIN_ID และ ADMIN_PASSWORD ใน secrets (ดู README)")
        return

    if not st.session_state.get("is_admin"):
        with st.form("admin_login"):
            aid = st.text_input("ID แอดมิน")
            pw = st.text_input("รหัสผ่านแอดมิน", type="password")
            go = st.form_submit_button("เข้าสู่ระบบแอดมิน")
        if go:
            status, secs = db.check_admin(aid, pw, admin_id, admin_pw)
            if status == "ok":
                st.session_state["is_admin"] = True
                st.rerun()
            login_feedback(status, secs)
        return

    if st.button("ออกจากระบบแอดมิน", key="admin_logout"):
        st.session_state.pop("is_admin", None)
        st.rerun()

    pending = len(db.list_requests())
    t1, t2, t3 = st.tabs(["หัวข้อและผลโหวต", "รายชื่อ", f"คำขอเปลี่ยนชื่อ ({pending})"])
    with t1:
        admin_topics()
    with t2:
        admin_users()
    with t3:
        admin_requests()


# ---------- เริ่มทำงาน ----------

st.title("🗳️ โหวต")

try:
    db.get_pool()
except Exception:
    # บันทึกรายละเอียดไว้ใน log ฝั่งเซิร์ฟเวอร์ ไม่แสดง stack trace ให้ผู้ใช้เห็น
    log.exception("เชื่อมต่อ Supabase ไม่ได้")
    st.error(
        "เชื่อมต่อฐานข้อมูลไม่ได้ในตอนนี้ กรุณาลองใหม่ภายหลัง "
        "(ผู้ดูแล: ตรวจ SUPABASE_DB_URL ใน secrets และดูว่าโปรเจกต์ Supabase ไม่ได้ถูก pause)"
    )
    st.stop()

show_flash()
tab_vote, tab_admin = st.tabs(["โหวต", "แอดมิน"])
with tab_vote:
    voter_tab()
with tab_admin:
    admin_tab()
