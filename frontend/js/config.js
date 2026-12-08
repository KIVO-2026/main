/*
 * ตั้งค่าการเชื่อมต่อ (แก้ไฟล์นี้ก่อน Deploy)
 *
 * API_BASE : URL ของ Backend ที่ Deploy แล้ว เช่น https://kivo-api.onrender.com
 *
 * ห้ามใส่รหัสผ่าน, รหัสฐานข้อมูล, SECRET_KEY หรือ GROQ_API_KEY ในไฟล์นี้เด็ดขาด
 * (ค่าลับทั้งหมดอยู่ใน Environment ของ Backend เท่านั้น)
 */
window.KVC_CONFIG = {
  API_BASE: "https://kivo-api-fn6a.onrender.com"
};
