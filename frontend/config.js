// Cấu hình giao diện. Đây là tệp DUY NHẤT cần sửa khi có tài nguyên thật.
// Không để khóa hay mật khẩu AWS trong tệp này (repo công khai).
window.APP_CONFIG = {
  // WebSocket URL của API Gateway, dạng:
  // wss://<api-id>.execute-api.us-east-1.amazonaws.com/<stage>
    WS_URL: "wss://[g40z1bz7fd.execute-api.us-east-1.amazonaws.com/prod](https://g40z1bz7fd.execute-api.us-east-1.amazonaws.com/prod)",

  // true: trang tự gửi yêu cầu để Lambda thử trả về tọa độ giả (dùng khi test riêng).
  // false: chỉ nhận dữ liệu thật do BusBroadcast đẩy xuống.
  TEST_MODE: false,

  // Tệp tuyến 06 (HCMUTE -> Bệnh viện Phạm Ngọc Thạch) lấy từ OpenStreetMap.
  ROUTE_URL: "route06.json",

  // Tâm bản đồ khi chưa tải được tuyến (HCMUTE).
  MAP_CENTER: [10.8499, 106.7724],
  MAP_ZOOM: 14
};
