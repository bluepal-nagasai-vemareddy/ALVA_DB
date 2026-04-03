# import torch
# from TTS.api import TTS
# import os

# device = "cpu"

# tts = TTS("tts_models/multilingual/multi-dataset/your_tts").to(device)

# tts.tts_to_file(
#     text="We're happy to help you schedule an appointment. To get started, what type of service are you looking for?",
#     speaker="female-en-5",   # ✅ REQUIRED
#     language="en",           # ✅ REQUIRED
#     file_path="output.wav"
# )

# os.system("start output.wav")

# print("Done ✅")

# import pyttsx3

# engine = pyttsx3.init()
# engine.say("We're happy to help you schedule an appointment. To get started, what type of service are you looking for?")
# engine.runAndWait()

# from TTS.api import TTS
# import torch
# import sounddevice as sd

# # Load model (do this once)
# device = "cpu"
# tts = TTS("tts_models/en/ljspeech/tacotron2-DDC").to(device)

# def speak(text):
#     # Generate audio as numpy array (NOT file)
#     wav = tts.tts(text=text)

#     # Play instantly
#     sd.play(wav, samplerate=22050)
#     sd.wait()

# # Test
# speak("I'm happy to help with your appointment, but it seems like you've strayed a bit from our conversation. Let's get back on track with your dental service appointment. How can I assist you today?")


# from TTS.api import TTS
# import os

# tts = TTS("tts_models/en/ljspeech/tacotron2-DDC")

# tts.tts_to_file(
#     text="We're happy to help you schedule an appointment.",
#     file_path="output.wav"
# )

# os.system("start output.wav")



# import pyttsx3

# engine = pyttsx3.init()

# # 🔽 Reduce speed (default ~200)
# engine.setProperty('rate', 140)

# engine.say("We're happy to help you schedule an appointment. To get started, what type of service are you looking for?")
# engine.runAndWait()


import pyttsx3

engine = pyttsx3.init()

# 🔽 Speed
engine.setProperty('rate', 140)

# 🔊 Volume
engine.setProperty('volume', 1.0)

# 👩 Female voice
voices = engine.getProperty('voices')
engine.setProperty('voice', voices[1].id)   # try index 1

engine.say("We're happy to help you schedule an appointment. To get started, what type of service are you looking for?")
engine.runAndWait()