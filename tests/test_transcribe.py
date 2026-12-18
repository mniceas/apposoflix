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

    def test_escolhe_audio_original(self):
        pt = Track("audio", stream=1, language="pt-br", default=True)
        en = Track("audio", stream=2, language="eng")
        self.assertIs(pick_audio([pt, en]), en)
        self.assertIs(pick_audio([pt]), pt)
