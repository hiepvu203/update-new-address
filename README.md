# update-the-new-address-HR

Tool chuyển địa chỉ cũ của nhân viên sang địa chỉ mới (sau sáp nhập tỉnh/xã), dựa trên danh mục
`Danh_Muc_TinhThanh_PhuongXa_CuMoi`.

## Chức năng

- **Xử lý hàng loạt**: chọn file `.xlsx` danh sách nhân viên, tool điền 3 cột `Tỉnh mới`,
  `Phường xã mới`, `địa chỉ mới` bên cạnh dữ liệu gốc và trả lại file kết quả.
- **Xử lý đơn lẻ**: nhập một địa chỉ cũ, nhận tỉnh mới / xã phường mới / địa chỉ mới.
- **Danh mục địa chỉ**: xem, tìm kiếm, lọc, phân trang (50 dòng/trang), thêm/sửa/xóa các cặp
  xã cũ → xã mới và lưu lại JSON.

## Cài đặt

Yêu cầu Python 3.10+ và `openpyxl`:

```powershell
pip install openpyxl
```

Tkinter có sẵn trong bản Python trên Windows.

## Chạy

```powershell
python main.py
```

Hoặc dùng dòng lệnh:

```powershell
python -m app.cli match "440 Vũ Hữu Lợi, Cửa Nam, Thành phố Nam Định, Nam Định"
python -m app.cli process "docs/Địa chỉ cũ.xlsx"
```

## Cấu trúc

```
docs/                     file dữ liệu gốc (xlsx)
data/mapping.json         danh mục địa chỉ - nguồn dữ liệu chính, sửa trực tiếp trong app
scripts/build_mapping.py  nhập lại danh mục từ xlsx (chỉ dùng khi nhập lần đầu)
app/core.py               chuẩn hóa và đối chiếu địa chỉ
app/excel_io.py           đọc/ghi file nhân viên
app/ui.py                 giao diện desktop (Tkinter)
app/cli.py                giao diện dòng lệnh
main.py                   chạy app
```

> `scripts/build_mapping.py` sẽ **ghi đè** `data/mapping.json`. Đừng chạy sau khi đã sửa danh mục
> trong app, trừ khi muốn nhập lại từ đầu.

## Quy tắc đối chiếu

Địa chỉ cũ được tách theo dấu phẩy, đọc từ phải sang trái:

```
[số nhà/thôn/đường/tổ dân phố...], [xã/phường cũ], [huyện/thành phố cũ], [tỉnh cũ]
```

- Tỉnh cũ → tỉnh mới theo cột "Gộp từ các tỉnh cũ".
- Xã cũ được dò trong danh mục; nếu trùng tên ở nhiều nơi thì ưu tiên huyện cũ khớp với
  gợi ý huyện trong dữ liệu.
- Địa chỉ không có phần thôn/số nhà vẫn xử lý được: `[xã cũ, huyện cũ, tỉnh cũ]`.
- Địa chỉ mới giữ nguyên phần thôn/số nhà/đường cũ, thay xã và tỉnh.
- Không có huyện trong địa chỉ vẫn xử lý được (dạng chỉ có xã + tỉnh).

## Trạng thái kết quả

- `ok`: khớp chính xác, một kết quả duy nhất.
- `inferred`: không tìm thấy xã cũ, suy luận theo tên huyện/thành phố cũ (ví dụ
  `TP Nam Định` → `Phường Nam Định`). Vẫn điền kết quả nhưng được liệt kê ở sheet
  **Cần kiểm tra** của file xuất ra.
- `ambiguous`: nhiều xã mới cùng khớp. Không điền xã/địa chỉ, chỉ điền tỉnh nếu chắc chắn;
  các ứng viên nằm ở sheet **Cần kiểm tra**.
- `ward_not_found` / `province_not_found`: không tìm được trong danh mục; ghi vào sheet
  **Cần kiểm tra**.
