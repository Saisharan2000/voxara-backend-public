"""Test Deepgram API connection"""
import os
from dotenv import load_dotenv
from deepgram import DeepgramClient, PrerecordedOptions

# Load environment
load_dotenv()
api_key = os.getenv("DEEPGRAM_API_KEY")

print(f"Testing Deepgram API...")
print(f"API Key loaded: {api_key[:20]}..." if api_key else "ERROR: No API key found")

if not api_key:
    print("❌ DEEPGRAM_API_KEY not found in .env file")
    exit(1)

try:
    # Initialize client
    client = DeepgramClient(api_key)
    print(f"✅ Client initialized")
    
    # Create a minimal test audio file (silence)
    import wave
    import struct
    test_audio_path = "test_audio.wav"
    
    # Create 1 second of silence
    with wave.open(test_audio_path, 'w') as wav_file:
        wav_file.setnchannels(1)  # Mono
        wav_file.setsampwidth(2)  # 16-bit
        wav_file.setframerate(16000)  # 16kHz
        
        # Write 1 second of silence
        silence = [0] * 16000
        wav_file.writeframes(struct.pack(f'{len(silence)}h', *silence))
    
    print(f"✅ Created test audio file")
    
    # Test transcription
    with open(test_audio_path, "rb") as audio:
        buffer_data = audio.read()
    
    options = PrerecordedOptions(
        model="nova-2",
        smart_format=True,
        language="en-US"
    )
    
    print(f"🔄 Sending test request to Deepgram...")
    response = client.listen.rest.v("1").transcribe_file(
        {"buffer": buffer_data},
        options
    )
    
    print(f"✅ SUCCESS! Deepgram API is working")
    print(f"Response: {response.results.channels[0].alternatives[0].transcript}")
    
    # Cleanup
    os.remove(test_audio_path)
    
except Exception as e:
    print(f"❌ FAILED: {e}")
    import traceback
    traceback.print_exc()
    exit(1)
