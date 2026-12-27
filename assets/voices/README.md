Giọng mẫu để VieNeu-TTS nhân bản giọng: file .wav 3-8 giây, giọng rõ, không nhạc nền, không tiếng vang.
Mặc định dùng giọng có sẵn của VieNeu-TTS (đặt VOICE=<tên giọng> trong .env, nghe thử: python scripts/voice_test.py).
Muốn dùng giọng riêng: đặt file vào đây và set VOICE_REF=assets/voices/ten_file.wav trong .env
Chỉ nhân bản giọng của chính bạn hoặc người đã đồng ý.
Mẹo chuyển đổi: ffmpeg -i ghi_am.m4a -ac 1 -ar 44100 -t 8 assets/voices/giong_toi.wav
