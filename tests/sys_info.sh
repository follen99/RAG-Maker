#!/bin/bash

echo "========================================"
echo "    RAG TEST - SYSTEM INFO SNAPSHOT     "
echo "========================================"
echo "Data e Ora : $(date '+%Y-%m-%d %H:%M:%S')"
echo ""

echo "[OS & KERNEL]"
grep "PRETTY_NAME" /etc/os-release | cut -d '"' -f 2
echo "Kernel     : $(uname -r)"
echo ""

echo "[CPU]"
lscpu | grep "Model name:" | sed -e 's/Model name:[[:space:]]*//'
echo "Cores      : $(nproc)"
echo ""

echo "[RAM]"
free -h | grep Mem | awk '{print "Totale: " $2 " | Usata: " $3 " | Libera: " $4}'
echo ""

echo "[GPU & VRAM]"
if command -v nvidia-smi &> /dev/null; then
    # Estrae Nome, Versione Driver e VRAM Totale
    nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader | awk -F', ' '{print "Modello    : " $1 "\nDriver     : " $2 "\nVRAM Totale: " $3}'
    # Estrae la versione di CUDA
    echo "CUDA Ver.  : $(nvidia-smi | grep -o 'CUDA Version: [0-9\.]*' | awk '{print $3}')"
else
    echo "ATTENZIONE: nvidia-smi non trovato. Potresti avere una GPU AMD o i driver proprietari NVIDIA non sono caricati."
    echo "Hardware grafico rilevato:"
    lspci | grep -E "VGA|3D" | sed -e 's/^.*: //'
fi
echo "========================================"