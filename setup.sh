set -x
cd "$HOME/openclaw-asr"
curl -sSL -o w.tar.gz https://github.com/ggml-org/whisper.cpp/archive/refs/heads/master.tar.gz
tar xzf w.tar.gz
cmake -S whisper.cpp-master -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j --target whisper-cli
curl -sSL -o ggml-small.en.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en.bin
echo READY > status.txt
