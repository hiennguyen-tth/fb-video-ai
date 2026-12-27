Giọng mẫu cho viXTTS: file .wav mono, 6-15 giây, giọng rõ, không nhạc nền, không tiếng vang.
Mặc định dùng giọng mẫu đi kèm model (models/viXTTS/vi_sample.wav).
Muốn dùng giọng khác: đặt file vào đây và set VOICE_REF=assets/voices/ten_file.wav trong .env
Chỉ clone giọng của chính bạn hoặc người đã đồng ý.
Mẹo chuyển đổi: ffmpeg -i ghi_am.m4a -ac 1 -ar 22050 assets/voices/giong_toi.wav
