# 🗳️ ระบบโหวต (Streamlit + Supabase)

- แอดมิน: สร้าง/แก้ไข/ลบหัวข้อและตัวเลือก, เปิด/ปิดรับโหวต, ดูผลเป็นกราฟและตารางพร้อมเปอร์เซ็นต์, ดาวน์โหลดผล CSV, เพิ่ม/แก้ไข/ลบรายชื่อ, อนุมัติคำขอเปลี่ยนชื่อ
- user: เลือกชื่อ + รหัสผ่านที่แอดมินตั้งให้ → โหวตได้หัวข้อละ 1 ครั้ง, ขอเปลี่ยนชื่อได้ (รอแอดมินอนุมัติ), **ไม่เห็นผลโหวต**

## 1) สร้างฐานข้อมูล Supabase
1. สมัครที่ https://supabase.com แล้วสร้างโปรเจกต์ใหม่ (แพ็กเกจ Free) ตั้งรหัสผ่าน database แล้วจดไว้
2. เมื่อโปรเจกต์พร้อม กดปุ่ม **Connect** ที่หัวหน้าโปรเจกต์ → เลือก **Session pooler** → คัดลอก connection string
   - ต้องเป็น Session pooler เท่านั้น เพราะ Streamlit Cloud ต่อผ่าน IPv4 ส่วน Direct connection เป็น IPv6 จะต่อไม่ติด
   - แทนที่ `[YOUR-PASSWORD]` ด้วยรหัสผ่านจริง ถ้ามีอักขระพิเศษ (`@ : / # ?`) ให้แปลงเป็น `%40 %3A %2F %23 %3F`
   - ต่อท้ายด้วย `?sslmode=require`
3. ไม่ต้องสร้างตารางเอง แอปจะสร้างตารางและเปิด Row Level Security ให้อัตโนมัติตอนเปิดครั้งแรก
4. Supabase Free จะ pause โปรเจกต์ที่ไม่มีการใช้งานนาน ถ้าแอปขึ้นว่าเชื่อมต่อไม่ได้
   ให้เข้า dashboard แล้วกด Restore/Resume ข้อมูลไม่หาย แล้วรอสักครู่ก่อนลองใหม่

## 2) ตั้ง ID และรหัสผ่านแอดมิน
กำหนดใน secrets ด้วย `ADMIN_ID` และ `ADMIN_PASSWORD` (ดูตัวอย่างใน `.streamlit/secrets.toml.example`)
ค่าเหล่านี้อยู่ใน secrets เท่านั้น ห้ามเขียนลงโค้ดหรือไฟล์ที่ขึ้น GitHub
ควรตั้งรหัสให้ยาวและเดายาก โดยเฉพาะเมื่อเปิด demo สาธารณะ

## 3) รันในเครื่อง
```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # แล้วแก้ใส่ค่าจริง
streamlit run app.py
```

## 4) ขึ้น GitHub
สร้าง repo ว่างบน github.com ก่อน แล้วรัน:
```bash
git init
git add .
git status          # ตรวจว่า .streamlit/secrets.toml ไม่อยู่ในรายการ
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/<ชื่อคุณ>/<ชื่อ-repo>.git
git push -u origin main
```

## 5) Deploy บน Streamlit Community Cloud
1. เข้า https://share.streamlit.io แล้วล็อกอินด้วย GitHub
2. New app → เลือก repo/branch → Main file path: `app.py`
3. Advanced settings → Secrets → วางเนื้อหาแบบเดียวกับ `secrets.toml.example` (ใส่ค่าจริง)
4. กด Deploy แล้วจะได้ลิงก์ demo

## ข้อควรรู้
- รหัสผ่าน User ตั้งได้ตามต้องการ ขั้นต่ำ 1 ตัวอักษร รองรับอักขระทั่วไปและรหัสผ่านยาว
- ใส่รหัสผ่านผิด 5 ครั้ง จะถูกล็อก 5 นาที (นับในฐานข้อมูล) แอดมินรีเซ็ตรหัสของ user เพื่อปลดล็อกได้
- hash รหัสผ่านใหม่ใช้ SHA-256 ร่วมกับ bcrypt และยังตรวจสอบ hash แบบเดิมได้ ผู้ใช้เดิมจึงไม่ต้องเปลี่ยนรหัสผ่าน
- ลบ user = ลบโหวตของคนนั้นด้วย ผลโหวตจึงเปลี่ยนตาม
- ชื่อซ้ำกันไม่ได้
- หากแก้ไขตัวเลือกโหวต ตัวเลือกที่ยังใช้ข้อความเดิมจะคงคะแนนเดิมไว้ หากลบตัวเลือก คะแนนของตัวเลือกนั้นจะถูกลบตามไปด้วย
- ตารางทั้งหมดเปิด RLS และไม่มี policy จึงอ่านผ่าน Supabase API (anon key) ไม่ได้ แอปไม่ใช้ API key ของ Supabase เลย ใช้แค่ connection string ที่เก็บใน secrets
