"""Vietnamese narration for the shared MP3 tool. No automatic provider switching."""
import asyncio
import re
import wave

import voice_note
import winproc

# tempo, pitch ratio, sentence gap, scene gap (seconds)
STYLES = {"warm": (.94, .97, .32, .67), "wuxia": (.92, .95, .42, .92),
          "night": (.90, .98, .48, 1.08)}


def plan(turns, style):
    tempo, pitch, gap, scene = STYLES[style]
    result = []
    for turn in turns:
        for paragraph in re.split(r"\n\s*\n", turn):
            words = voice_note.spoken(paragraph)
            first = True
            while words:
                stops = list(re.finditer(r'[.!?…]+[”’»"]?(?=\s|$)', words[:221]))
                stops = [s for s in stops if s.end() <= 220 and
                         (s.end() == len(words) or words[s.end()].isspace()) and
                         not re.search(r'\b(?:TS|ThS|PGS|TP|BS|GS)\.$', words[:s.end()])]
                if stops:
                    cut = stops[0].end()
                elif len(words) <= 220:
                    cut = len(words)
                else:
                    breaks = list(re.finditer(r'[,;:]\s', words[:221]))
                    cut = breaks[-1].end() if breaks else words.rfind(" ", 0, 221)
                    if cut <= 0:
                        cut = 220
                line, words = words[:cut].strip(), words[cut:].strip()
                end = line.rstrip('”’»"')
                speed = tempo
                if style == "wuxia":
                    speed = 1.04 if end.endswith("!") else (.84 if len(line) < 48 else tempo)
                elif style == "night":
                    speed = .84 if end.endswith(("?", "…", "...")) else (.95 if len(line) > 90 else tempo)
                pause = gap if end.endswith((".", "?", "!")) else .13
                if end.endswith(("…", "...", "?")):
                    pause = gap * 1.55
                result.append((line, speed, pitch, scene if first else 0, pause))
                first = False
                if len(result) > 300:
                    raise ValueError("Quá 300 đoạn đọc, hãy chia thành nhiều phần.")
    if not result:
        raise ValueError("Thiếu nội dung đọc.")
    return result


async def process(encoder, data, speed, pitch):
    # Compensate pitch-induced duration change. Normalize each sentence before joining.
    filters = (f"aresample=24000,asetrate={round(24000*pitch)},aresample=24000,"
               f"atempo={speed/pitch:.5f},loudnorm=I=-18:TP=-2:LRA=8")
    proc = await asyncio.create_subprocess_exec(
        encoder, "-loglevel", "error", "-i", "pipe:0", "-af", filters,
        "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        **winproc.kwargs_no_window())
    try:
        pcm, _ = await asyncio.wait_for(proc.communicate(data), 60)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode or not pcm:
        raise ValueError("Không xử lý được âm thanh của một câu.")
    return pcm


async def render(path, plan, encoder, synth):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 24000, 0, "NONE", ""))
        previous = 0
        for line, speed, pitch, boundary, pause in plan:
            pcm = await process(encoder, await synth(line), speed, pitch)
            if out.getnframes():
                out.writeframesraw(bytes(2 * round(24000 * max(previous, boundary))))
            out.writeframesraw(pcm)
            previous = pause
        return out.getnframes() / 24000
