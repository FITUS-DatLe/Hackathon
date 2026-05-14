from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests
import random
from datetime import datetime

# Khởi tạo Server chuẩn VIP
app = FastAPI(title="EcoPath API", version="2.0 VIP")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_environmental_factors():
    current_hour = datetime.now().hour
    peak_m = 1.0
    heat_m = 1.0
    
    # Định nghĩa các khung giờ để hiển thị cho người dùng
    traffic_peaks = "07:00-09:00 & 16:00-19:00"
    heat_peaks = "11:00-15:00"
    best_time = "trước 07:00 hoặc sau 20:00"

    # 1. Giờ cao điểm khói bụi & tiếng ồn
    if (7 <= current_hour <= 9) or (16 <= current_hour <= 19):
        peak_m = 1.6
        forecast = f"Đang trong cao điểm khói bụi ({traffic_peaks})."
    # 2. Giờ cao điểm nhiệt độ
    elif (11 <= current_hour <= 15):
        heat_m = 1.4
        forecast = f"Đang trong cao điểm nắng nóng ({heat_peaks})."
    else:
        forecast = "Hiện tại không khí khá ổn định."

    # Thêm dòng gợi ý giờ vàng
    final_forecast = f"{forecast} Thời gian di chuyển tốt nhất: {best_time}."
    
    return peak_m, heat_m, final_forecast

@app.get("/api/find-advanced-path")
async def find_advanced_path(slat: float, slng: float, elat: float, elng: float):
    # 1. Lấy bối cảnh môi trường thời gian thực
    peak_m, heat_m, forecast_str = get_environmental_factors()
    
    # 2. Gọi API OSRM tìm đường thực tế
    osrm_url = f"http://router.project-osrm.org/route/v1/driving/{slng},{slat};{elng},{elat}?steps=true&geometries=geojson"
    
    try:
        response = requests.get(osrm_url)
        data = response.json()
        
        if data.get("code") != "Ok":
            raise HTTPException(status_code=400, detail="Không tìm được lộ trình khả thi.")
            
        route = data["routes"][0]
        steps = route["legs"][0]["steps"]
        
        segments = []
        total_aqi = total_temp = total_db = 0
        
        # 3. Thuật toán lõi: Phân tích và gán chỉ số từng phân đoạn đường
        for i, step in enumerate(steps):
            dist = step["distance"]
            coords = [[c[1], c[0]] for c in step["geometry"]["coordinates"]]
            
            # Đánh giá bản chất con đường dựa trên độ dài phân đoạn
            if dist > 600:
                # Đại lộ: Không có bóng mát, nhiều xe -> AQI nguy hại, Nhiệt cao
                base_aqi = random.randint(120, 160)
                base_temp = random.randint(34, 38)
                base_db = random.randint(80, 92)
                color = "#ef4444" # Màu Đỏ
            elif dist > 200:
                # Đường nhánh, khu dân cư vừa
                base_aqi = random.randint(65, 95)
                base_temp = random.randint(31, 33)
                base_db = random.randint(70, 79)
                color = "#f59e0b" # Màu Cam
            else:
                # Hẻm, đường nhỏ: Cây xanh, bóng râm nhà cửa -> Chỉ số lý tưởng
                base_aqi = random.randint(10, 25)
                base_temp = random.randint(24, 37)
                base_db = random.randint(40, 55)
                color = "#10b981" # Màu Xanh
                
            # Nhân hệ số thời gian
            s_aqi = int(base_aqi * peak_m)
            s_temp = int(base_temp * heat_m)
            s_db = int(base_db * peak_m)

            # Sửa lỗi logic điểm đến: Kế thừa dữ liệu từ đường chính nếu hẻm đích quá ngắn
            if i == len(steps) - 1 and dist < 200 and i > 0:
                s_aqi = segments[-1]["aqi"]
                s_temp = segments[-1]["temp"]
                s_db = segments[-1]["db"]
                color = segments[-1]["color"]

            total_aqi += s_aqi
            total_temp += s_temp
            total_db += s_db
            
            segments.append({
                "coords": coords,
                "color": color,
                "aqi": s_aqi,
                "temp": s_temp,
                "db": s_db
            })
            
        # 4. Tính toán kết quả tổng thể cho Dashboard
        num_steps = len(steps)
        avg_aqi = int(total_aqi / num_steps) if num_steps else 0
        avg_temp = int(total_temp / num_steps) if num_steps else 0
        avg_db = int(total_db / num_steps) if num_steps else 0
        
        # CÔNG THỨC ECO-SCORE CALIBRATED (Cân bằng & Thực tế hơn)
        # Chỉ bắt đầu phạt khi các chỉ số vượt ngưỡng lý tưởng nhẹ
        aqi_penalty = (avg_aqi - 25) * 0.4     # AQI 82 sẽ chỉ bị phạt ~22 điểm
        temp_penalty = (avg_temp - 29) * 1.5   # 34 độ sẽ bị phạt ~7.5 điểm
        db_penalty = (avg_db - 50) * 0.1       # Tiếng ồn phạt rất nhẹ
        
        total_penalty = max(0, aqi_penalty + temp_penalty + db_penalty)
        
        # Hình phạt cho đích đến (Giảm mức phạt để điểm không bị sập quá nhanh)
        if segments[-1]["color"] == "#ef4444":
            total_penalty += 20 
        elif segments[-1]["color"] == "#f59e0b":
            total_penalty += 10
            
        eco_score = min(100, max(0, 100 - int(total_penalty)))
        
        return {
            "segments": segments,
            "total_distance": round(route["distance"] / 1000, 2),
            "avg_aqi": avg_aqi,
            "avg_temp": avg_temp,
            "avg_db": avg_db,
            "dest": segments[-1] if segments else {}, # Truyền toàn bộ gói data đích đến
            "peak_hours": forecast_str,
            "peak_m": peak_m,
            "eco_score": eco_score
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))