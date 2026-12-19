"""Speak, transcribe and translate in a few lines. Run with PLOTWEAVER_API_KEY set."""

from plotweaver import PlotWeaver

client = PlotWeaver()

speech = client.speech.create(text="Ẹ kú àárọ̀, ẹ káàbọ̀ sí PlotWeaver.", language="yo")
speech.save("welcome.wav")
print(f"Saved welcome.wav ({speech.duration:.1f} s, voice {speech.voice})")

heard = client.transcriptions.create(file="welcome.wav")
print("Heard:", heard.text, heard.languages_detected)

english = client.translations.create(text=heard.text, source_language="yo", target_language="en")
print("In English:", english.text)
