# Navidrome checks the release hashes again before opening its database.
FROM scratch
ADD --checksum=sha256:bca0b84ab29359f364a645fba968c4574b9bc81ef58c6f33d03957ae33b50cfc --chmod=0444 \
    https://github.com/NeptuneHub/AudioMuse-AI-NV-plugin/releases/download/v9/audiomuseai.ndp /plugins/audiomuseai.ndp
ADD --checksum=sha256:ce3fb82d9ee80a1cb0e548f9b0560ead52378ee2b4e826fd9459b4acf7075d89 --chmod=0444 \
    https://raw.githubusercontent.com/NeptuneHub/AudioMuse-AI-NV-plugin/9e71f91547fad1bc182f43d6e7b63a393156ca64/LICENSE /licenses/audiomuseai.LICENSE
ADD --checksum=sha256:a9196e5b4e2c2eb2aaccb9f35c9faf6f488fe9081ff5685b1556901686c7540f --chmod=0444 \
    https://github.com/J0R6IT0/navidrome-lyrics-plugin/releases/download/v7.2.0/nd-lyrics.ndp /plugins/nd-lyrics.ndp
ADD --checksum=sha256:29a9d6e9bd0ede0fe2422fb2d7785955c9d530b56121209f8f97031d80b9ed41 --chmod=0444 \
    https://raw.githubusercontent.com/J0R6IT0/navidrome-lyrics-plugin/b1a7b96a122bb945e8fd93b4ec69aa445971a3a6/LICENSE /licenses/nd-lyrics.LICENSE
