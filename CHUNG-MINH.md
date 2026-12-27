# Chứng minh tính đúng của các phần logic cốt lõi

Tài liệu này phát biểu các **bất biến** (mệnh đề phải đúng với mọi đầu vào hợp lệ), chứng minh ngắn gọn, và chỉ ra test nào kiểm chứng. Ba lớp kiểm chứng được dùng cùng lúc:

1. **Chứng minh bằng lời** (bên dưới) cho từng mệnh đề.
2. **Kiểm thử dựa trên tính chất** (`tests/test_properties.py`, thư viện Hypothesis): máy sinh đầu vào ngẫu nhiên và tìm phản ví dụ. Mặc định 300 ví dụ mỗi mệnh đề; đã chạy 4.000 ví dụ mỗi mệnh đề mà không có phản ví dụ.
3. **Kiểm thử đột biến** (`tests/tools/mutation_check.py`): cố ý cài 27 lỗi vào code, mỗi lần một lỗi. Bộ test bắt được 27/27. Bước này kiểm tra chính bộ test.

```bash
python -m pytest tests -q                                    # 47 test
HYP_EXAMPLES=4000 python -m pytest tests/test_properties.py  # chạy kỹ
python tests/tools/mutation_check.py                         # kiểm thử đột biến
```

## Phạm vi

Chứng minh được: logic thuần (chia thời gian, lịch đăng, làm tròn, lọc, máy trạng thái đăng bài).
**Không** chứng minh được bằng toán: video có bao nhiêu lượt xem, AI viết hay hay dở, Facebook phản hồi thế nào với từng tham số. Những phần đó chỉ kiểm chứng được bằng số liệu thật (`python -m app.stats`).

## Các mệnh đề

Ký hiệu: `n` số mẫu âm thanh, `sr` tần số lấy mẫu, `fps` số khung hình/giây.

### M1. Phụ đề là một phân hoạch của câu và của thời gian
`split_display(text, start, end, k)` trả về các dòng `(a_i, b_i, s_i)`.
- Nối các `s_i` theo thứ tự cho lại đúng câu gốc: mỗi từ được thêm vào đúng một nhóm theo thứ tự duyệt, nhóm cuối luôn được giữ.
- `a_1 = start`, `b_i = a_(i+1)`, `b_m = end`: thời lượng dòng `i` là `(end-start)·c_i/C` với `C = Σc_i`, nên tổng thời lượng bằng `end-start`.
- Mỗi dòng dài tối đa `k+3` từ: một nhóm đóng khi đạt `k` từ (hoặc `k+1` nếu từ kế tiếp kết thúc cụm), và nhóm đuôi ≤ 2 từ được gộp vào nhóm trước.

### M2. Karaoke: tổng thời lượng các từ bằng đúng thời lượng dòng
`karaoke_durations` dùng mốc tích luỹ `B_i = round(T·W_i/W)` với `W_i` là tổng trọng số đến từ thứ `i`, rồi `d_i = B_i − B_(i−1)`.
- `W_i` không giảm nên `B_i` không giảm, suy ra `d_i ≥ 0`.
- `Σd_i = B_n − B_0 = T − 0 = T` (tổng thu gọn).

Bản cũ làm tròn từng từ riêng lẻ nên có thể cho thời lượng âm ở dòng rất ngắn (đã sửa).

### M3. Hình và tiếng không lệch nhau
`scene_frames(n, sr, fps)` tính bằng số nguyên: `F = ⌈n·fps/sr⌉`, `P = round(F·sr/fps)`.
- `F/fps ≥ n/sr` nên không cắt mất âm thanh; `F − 1 < n·fps/sr` nên không thừa quá một khung hình.
- `|P/sr − F/fps| ≤ 1/(2·sr)`: mỗi cảnh lệch tối đa nửa mẫu. Với `m` cảnh, cả video lệch tối đa `m/(2·sr)` giây (12 cảnh ở 48 kHz: 0,125 ms).
- Nếu `fps | sr` (48000/30, 24000/30) thì `F·sr/fps` nguyên, độ lệch bằng đúng 0.

### M4. Cú máy phủ kín cảnh và khung cắt nằm trong ảnh
- `plan_shots` trả về `j/N, (j+1)/N` với `j = 0..N−1`: một phân hoạch của `[0,1]`. `N ≤ 4`, và nếu `N > 1` thì mỗi cú máy dài ít nhất 1,6 giây vì khi `sec/N < 1,6` ta đặt `N = ⌊sec/1,6⌋`.
- `crop_rect`: `z ≥ 1` nên `vw = sw/z ≤ sw`. Tâm được kẹp trong `[vw/2, sw − vw/2]` (khoảng này không rỗng vì `vw ≤ sw`), nên `0 ≤ left` và `left + vw ≤ sw`. Tương tự theo chiều dọc. `vw/vh = sw/sh` nên hình không méo.

### M5. Lịch hẹn giờ
Gọi `G` là khoảng cách nhỏ nhất giữa hai mốc giờ liên tiếp, tính cả vòng qua nửa đêm; độ lệch ngẫu nhiên `|j| ≤ 0,15·min(G, 1 giờ)`.
- (a) Mọi slot `≥ hiện tại + 20 phút`: mốc gốc `t ≥ earliest` và `clamp_slot` lấy `max(·, earliest)`.
- (b) Không ngày nào có quá `posts_per_day` bài. `clamp_slot` giữ slot trong đúng ngày của mốc gốc; mỗi slot cách mốc gốc `≤ 0,15·G < 0,5·G` nên mốc đó bị coi là đã dùng; mỗi ngày có đúng `posts_per_day` mốc. Thêm một lớp chặn độc lập: đếm số slot trong ngày trước khi xếp.
- (c) Hai bài bất kỳ cách nhau `≥ G − 2·0,15·G = 0,7·G`.
- (d) Chỉ từ chối xếp lịch khi 28 ngày tới thật sự kín.

Bản đầu của nhánh vi phạm (b) và (c) khi có mốc giờ sát nửa đêm (ví dụ 23:55): độ lệch đẩy slot sang ngày khác. Đã sửa bằng `clamp_slot` và khoảng cách vòng.

### M6. Giới hạn tải lên trong 24 giờ
Trước mỗi lần tải lên, số lần trong cửa sổ trượt 24 giờ phải `< daily_limit`; sau khi thêm một lần thì `≤ daily_limit`. Quy nạp theo số lần tải lên. Kiểm tra và ghi nằm trong cùng một khoá (`reserve`), nên đúng cả khi nhiều tiến trình chạy song song.

### M7. Hashtag
`limit_hashtags(text, L)` giữ lại đúng `L` hashtag khác nhau đầu tiên theo thứ tự xuất hiện, không đụng tới từ nào khác, và là phép luỹ đẳng: `f(f(x)) = f(x)` (sau lần đầu không còn hashtag trùng hay vượt quá `L`).

### M8. Đọc số thành chữ là đơn ánh và đọc ngược được
Với bộ đọc ngược viết độc lập trong test: `parse(read_int(n)) = n` cho **mọi** `n` từ 0 đến 1.000.000 (vét cạn) và ngẫu nhiên tới `10^18 − 1`. Hai số khác nhau không bao giờ đọc giống nhau. Số có số 0 đứng đầu (số điện thoại) và số từ `10^18` trở lên được đọc từng chữ số; bản cũ bị lỗi `IndexError` với số từ 19 chữ số (đã sửa).

### M9. Cổng chất lượng kịch bản
Với `R = SCRIPT_MAX_REWRITES`:
- Luôn dừng sau tối đa `1 + 2R` lần gọi AI (vòng lặp chạy đúng `R` lần, mỗi lần tối đa một lần viết lại và một lần chấm).
- Kịch bản trả về có điểm bằng điểm cao nhất trong các bản đã chấm (bản mới chỉ thay bản cũ khi điểm `≥`).
- Bị loại khi và chỉ khi điểm cao nhất đó `< SCRIPT_REJECT_SCORE`.

### M10. Lọc chủ đề
`similar` đối xứng và phản xạ (hệ số Jaccard trên tập từ khoá). Kết quả của `pick`: không quá `count` chủ đề, đôi một không trùng ý, không trùng chủ đề đã làm, đều đạt ngưỡng điểm và không thuộc nhóm cần quay thật.

### M11. Cập nhật `.env`
`upgrade` luỹ đẳng; mọi dòng không thuộc danh sách quản lý (key, token, giọng đọc) được giữ nguyên văn; giá trị hợp lệ do người dùng chọn (`TTS_ENGINE=macsay`, `AUTO_CLEAN=off`) không bị đổi; dòng dạng `export KEY=...` được xử lý tại chỗ.

### M12. Đăng ngay: mỗi mốc giờ tối đa một bài
`open_publish_windows` chỉ mở mốc `t` khi `0 ≤ now − t ≤ 45 phút` và chưa có bài nào đăng từ thời điểm `t`. Sau khi đăng một bài ở thời điểm `x ≥ t`, điều kiện thứ hai sai với mọi mốc `≤ x`, nên giữa hai mốc liên tiếp có tối đa một bài.

### M13. Không đăng trùng (máy trạng thái của `post_to_page`)
Trạng thái của một cặp (video, trang): *chưa có bản ghi* → `uploading` → `finished` → `done`.
- Chỉ trạng thái *chưa có bản ghi* mới được gọi `start_session`; bản ghi `uploading` được ghi ra đĩa ngay sau khi có `video_id`, trước khi tải dữ liệu.
- Mọi lần chạy sau (kể cả tác vụ chạy nền) thấy đã có bản ghi thì dừng, trừ khi người dùng chủ động dùng `--force`.
- Mốc giờ được giữ **trước** khi tải lên và chỉ được trả lại nếu lỗi xảy ra trước lệnh `finish`. Nếu `finish` lỗi mạng thì giữ nguyên, vì Facebook có thể đã nhận bài.
- `finish` chỉ gửi lại khi Graph API trả lỗi đã phân tích được và nêu đúng tên tham số tuỳ chọn; lỗi HTTP/mạng không bao giờ được gửi lại.

Kiểm chứng bằng test tiêm lỗi ở từng bước (`test_failed_upload_releases_slot_but_failed_finish_keeps_it`) và test 4 luồng giữ chỗ đồng thời (`test_concurrent_reservations_never_share_a_slot`).

## Lỗi tìm được trong đợt rà soát này

| Lỗi | Cách phát hiện |
|---|---|
| Mốc giờ sát nửa đêm bị xếp trùng ngày, hai bài cách nhau vài giây | kiểm thử tính chất M5 + người rà soát độc lập |
| Karaoke có thời lượng âm ở dòng rất ngắn | kiểm thử tính chất M2 |
| Đọc số từ 19 chữ số làm hỏng cả video | kiểm thử tính chất M8 |
| Hai tiến trình có thể nhận cùng một mốc giờ | người rà soát độc lập |
| `finish` có thể gửi lại sau lỗi 504 nếu trang lỗi có chữ "title" | người rà soát độc lập |
| Một reel hỏng làm `app.stats` báo 0 cho mọi reel | người rà soát độc lập |
| `upgrade_env` bỏ sót dòng `export`, đổi cả `TTS_ENGINE=macsay` | người rà soát độc lập |
| `app.topics` crash khi AI trả sai dạng | người rà soát độc lập |
| `app.clean` có thể xoá video còn chờ đăng lên trang thứ hai | người rà soát độc lập |
| Chế độ đăng ngay có thể đăng hai bài trong cùng một mốc giờ | người rà soát độc lập |
