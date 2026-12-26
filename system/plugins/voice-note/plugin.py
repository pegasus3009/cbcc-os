"""Plugin bundled: tool javis_voice_note - a short spoken message attached to the answer (0.202.0).

Idea from OpenMausBot's voice notes. The audio is made by server/voice_note.py (Edge TTS) and saved in
the brain's attachments/voice/; the answer embeds it as a markdown link, which the dashboard draws as
an audio player and Telegram sends as a voice message (telegram_bot._send_voice). min_mode=safe: it writes a file.
"""
from __future__ import annotations

import voice_note


def register(ctx):
    async def _note(args, cctx):
        args = args or {}
        text = str(args.get("text") or "").strip()
        if not text:
            return "ERROR: thiếu 'text' (câu cần đọc thành tin thoại)."
        res = await voice_note.make(cctx.vault_root, text, voice=str(args.get("voice") or ""))
        if not res.get("ok"):
            return "ERROR: " + str(res.get("error") or "không tạo được tin thoại")
        rel = res["rel_path"]
        return (f"Đã ghi tin thoại ({res['chars']} ký tự, giọng {res['voice']}), lưu tại {rel}. "
                f"NHÚNG ngay vào câu trả lời bằng đúng dòng này: [🔊 Tin thoại]({rel}) "
                "và viết lại nội dung đó bằng chữ ngay dưới để người không nghe được vẫn đọc được.")

    ctx.register_tool(
        name="javis_voice_note",
        description=("Ghi một TIN THOẠI ngắn (tối đa 1000 ký tự) thành file mp3 rồi nhúng vào câu trả lời. "
                     "Dùng khi user muốn NGHE thay vì đọc (\"đọc cho tôi nghe\", \"gửi tin thoại\", báo cáo "
                     "buổi sáng để nghe lúc lái xe). Tham số: text (câu cần đọc, văn nói, không markdown), "
                     "voice (tuỳ chọn, tên giọng Edge như vi-VN-NamMinhNeural; bỏ trống thì tự chọn theo "
                     "ngôn ngữ). Sau khi gọi, nhúng link trả về vào câu trả lời."),
        handler=_note, min_mode="safe",
        schema={"type": "object", "properties": {
            "text": {"type": "string", "description": "Câu cần đọc thành tiếng (văn nói, tối đa 1000 ký tự)"},
            "voice": {"type": "string", "description": "Tên giọng Edge, bỏ trống để tự chọn"},
        }, "required": ["text"]},
    )

    async def _overview(args, cctx):
        import audio_overview
        import httpx
        import wave

        style = args.get("style", "standard")
        mode = args.get("mode", "dialogue" if style == "standard" else "read")
        try:
            path, seconds = await audio_overview.make(cctx.vault_root, args.get("turns"), mode,
                                                      style, args.get("provider", "local"))
        except httpx.HTTPError as exc:
            return f"ERROR: Voice Studio gặp lỗi kết nối hoặc phản hồi ({type(exc).__name__})."
        except (wave.Error, EOFError, KeyError, TypeError):
            return "ERROR: Voice Studio trả về dữ liệu không hợp lệ."
        except ValueError as exc:
            return f"ERROR: {exc}"
        except (OSError, TimeoutError, ImportError):
            return "ERROR: Kiểm tra quyền chạy Voice Studio, FFmpeg và dung lượng kho."
        title = "Trao đổi hai giọng" if mode == "dialogue" else "Bản đọc"
        return (f"Đã tạo MP3 dài {seconds} giây. Nhúng nguyên liên kết này để nghe và tải: "
                f"[{title} ({seconds} giây)]({path}). Ghi rõ nguồn đã dùng.")

    ctx.register_tool(
        name="javis_audio_overview", handler=_overview, min_mode="safe",
        description=(
            "Tạo MP3 tiếng Việt, mặc định VieNeu-TTS cục bộ. Dùng khi cần nghe tài liệu, bản đọc dài, "
            "podcast hoặc tổng quan âm thanh kiểu NotebookLM. Đọc nguồn được phép trước. "
            "Với dialogue, tự soạn kịch bản hai người thay phiên hỏi và giải thích tự nhiên, "
            "nêu nguồn, ý chính, số liệu, điểm cần xác minh và kết luận. Bám sát nguồn, không bịa. "
            "Kể truyện trên dashboard hoặc Zalo Fine dùng mode=read, style=warm (trầm ấm), "
            "wuxia (võ hiệp, chân ngôn, tu tiên), night (truyện đêm khuya, yêu cầu kiểu Nguyễn Ngọc Ngạn, "
            "dùng giọng có sẵn, không sao chép giọng). Ngăn cảnh bằng dòng trống. "
            "Chỉ dùng provider=edge khi người dùng yêu cầu Edge cho văn bản công khai. "
            "Trên Zalo chỉ tạo tệp trong kho, không tự gửi hoặc hứa đã gửi. "
            "Với read, giữ nguyên nội dung cần đọc, không tóm tắt. Viết tắt và số nên chuyển thành "
            "lời nói. Mỗi phần tối đa 12000 ký tự, chia phần khi dài hơn. Nhúng liên kết trả về."),
        schema={"type": "object", "properties": {
            "mode": {"type": "string", "enum": ["dialogue", "read"], "default": "dialogue"},
            "style": {"type": "string", "enum": ["standard", "warm", "wuxia", "night"]},
            "provider": {"type": "string", "enum": ["local", "edge"], "default": "local"},
            "turns": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 100,
                      "description": "Mỗi chuỗi là một lượt lời, bỏ nhãn người nói. Hội thoại bắt đầu "
                                     "bằng Quỳnh Anh, sau đó Mạnh Dũng. Bản đọc chuẩn dùng Quỳnh Anh, truyện dùng Mạnh Dũng hoặc Edge Nam Minh."},
        }, "required": ["turns"]},
    )
