import unittest

from apposoflix.plan import Track
from apposoflix.transcribe import Cue, clean, parse_srt, pick_audio, write_srt


class CleanTest(unittest.TestCase):
    def test_laco_vira_uma_fala(self):
        cues = [Cue(10 + i, 10.8 + i, "- I don't know what you're doing.") for i in range(18)]
        out = clean(cues)
        self.assertEqual([c.text for c in out], ["I don't know what you're doing."])

    def test_thank_you_inventado(self):
        cues = [Cue(5, 6, "Hello there."), Cue(100, 101, "Thank you."), Cue(200, 201, "Thank you."),
                Cue(2600, 2602, "Thanks for watching!")]
        self.assertEqual([c.text for c in clean(cues, duration=2700)], ["Hello there."])
        # um "Thank you." de verdade no meio do episódio fica
        self.assertEqual(len(clean([Cue(5, 6, "Thank you."), Cue(8, 9, "You're welcome.")], 2700)), 2)

    def test_marca_dagua_de_site_chines(self):
        # o whisper escreve a marca d'água de um site de vídeos chinês na abertura com música
        cues = [Cue(0, 4.2, "优优独播剧场——YoYo Television Series Exclusive"), Cue(60, 62, "爹 娘"),
                Cue(89, 91, "一步步走到了现在")]
        self.assertEqual([c.text for c in clean(cues, 2100)], ["爹 娘", "一步步走到了现在"])

    def test_emenda_pedacos_e_limita_duracao(self):
        cues = [Cue(1, 4, "Athena became obsessed with"), Cue(4.1, 4.5, "it."), Cue(10, 40, "Long one.")]
        out = clean(cues)
        self.assertEqual(out[0].text, "Athena became obsessed with it.")
        self.assertLessEqual(out[1].end - out[1].start, 7)

    def test_vazias_somem_e_srt_ida_e_volta(self):
        text = "1\n00:00:01,000 --> 00:00:02,000\n \n\n2\n00:00:03,000 --> 00:00:04,500\nOi.\n"
        out = clean(parse_srt(text))
        self.assertEqual(len(out), 1)
        self.assertEqual(parse_srt(write_srt(out))[0].start, 3.0)

    def test_l_no_lugar_do_i(self):
        from apposoflix.transcribe import fix_ells
        self.assertEqual(fix_ells("lf lt was me, l'd go. l know l'm late; I'll let all lots. ls it?"),
                         "If It was me, I'd go. I know I'm late; I'll let all lots. Is it?")

    def test_escolhe_audio_original(self):
        pt = Track("audio", stream=1, language="pt-br", default=True)
        en = Track("audio", stream=2, language="eng")
        self.assertIs(pick_audio([pt, en]), en)
        self.assertIs(pick_audio([pt]), pt)


class TranslateHelpersTest(unittest.TestCase):
    def test_tira_marcas_de_sdh(self):
        from apposoflix.translate import strip_for_translation as s
        self.assertEqual(s("[♪ tense music playing]"), "")
        self.assertEqual(s("NORA: What do you mean?"), "What do you mean?")
        self.assertEqual(s("- (gasps) <i>No way.</i>"), "No way.")

    def test_le_linhas_numeradas(self):
        from apposoflix.translate import parse_numbered
        self.assertEqual(parse_numbered("Aqui:\n5: Oi.\n6) Tudo bem?\n", 5, 2), ["Oi.", "Tudo bem?"])
        self.assertIsNone(parse_numbered("5: Oi.", 5, 2))          # faltou linha → refaz o lote

    def test_traduz_com_ollama_falso(self):
        import json, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from apposoflix.translate import model_for, translate_cues
        from apposoflix.transcribe import Cue

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/chat":
                    user = body["messages"][-1]["content"]
                    lines = [l for l in user.splitlines() if l[:1].isdigit()]
                    reply = "\n".join(l.split(":")[0] + ": PT " + l.split(":", 1)[1].strip() for l in lines)
                    raw = json.dumps({"message": {"content": reply}}).encode()
                else:
                    raw = b"{}"
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cues = [Cue(1, 2, "Hello."), Cue(3, 4, "[music]"), Cue(5, 6, "NORA: Bye.")] + \
                   [Cue(10 + i, 11 + i, f"Line {i}.") for i in range(25)]
            out = translate_cues(cues, "eng", model_for("translategemma:4b"),
                                 base=f"http://127.0.0.1:{srv.server_address[1]}")
            self.assertEqual([c.text for c in out[:2]], ["PT Hello.", "PT Bye."])
            self.assertEqual((out[1].start, out[1].end), (5, 6))      # tempos mantidos
            self.assertEqual(len(out), 27)                             # a fala só de [music] some
        finally:
            srv.shutdown()
            srv.server_close()
