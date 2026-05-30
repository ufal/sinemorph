#!/bin/bash
# ==============================================================================
# Slurm GPU Cluster Job Array Script - Trankit Subtitles Processing
# ==============================================================================
# Configured specifically for the LRC Cluster (UFAL) and your directory structure.
#
# Usage (run from the 'cluster_computing' project root directory):
#   sbatch scripts/run_trankit_array.sh
# ==============================================================================

# ------------------------------------------------------------------------------
# Slurm Job Allocation Directives (SBATCH)
# ------------------------------------------------------------------------------
# Set the human-readable job name
#SBATCH --job-name=trankit_subtitles_array

# Define output log files. %A is the master job ID, %a is the task ID in the array.
#SBATCH -o logs/trankit_subtitles_%A_%a.out
#SBATCH -e logs/trankit_subtitles_%A_%a.err

# Create a Job Array for indices 0 to 23 (24 subtitle chunks)
# We throttle the array with %4 to limit the number of parallel tasks to 4,
# preventing GPU node flooding and respecting cluster priority limits.
#SBATCH --array=0-23%4

# Select the GPU partition queue (gpu-ms is standard for Deep Learning Lab nodes)
#SBATCH -p gpu-ms

# Request exactly 1 GPU for the job instance
#SBATCH --gpus=1

# CPU cores per GPU task (highly useful for XML streaming and CC conversions)
#SBATCH --cpus-per-task=4

# Memory limit per task (Trankit models need ~6-8GB RAM)
#SBATCH --mem=12G

# Set the maximum run time limit (each chunk of ~500k sentences on GPU at ~9.3 sent/s takes ~15 hours)
#SBATCH --time=20:00:00

# ------------------------------------------------------------------------------
# Environment Setup (LRC Cluster CUDA & cuDNN Initialization)
# ------------------------------------------------------------------------------
# Print info about execution environment
echo "=================================================="
echo "Starting Slurm Task ID: $SLURM_ARRAY_TASK_ID"
echo "Running on Node:        $SLURM_SUBMIT_HOST"
echo "Date/Time:              $(date)"
echo "CUDA Device Assigned:   $CUDA_VISIBLE_DEVICES"
echo "=================================================="

# 1. Initialize Modules System if available
if [ -f /etc/profile.d/modules.sh ]; then
  source /etc/profile.d/modules.sh
fi

# 2. Set up CUDA and cuDNN environments (as recommended by LRC Wiki)
CUDA_version="11.8"
CUDNN_version="8.9.2"
CUDA_DIR_OPT=/opt/cuda/$CUDA_version
if [ -d "$CUDA_DIR_OPT" ] ; then
  echo "Loading CUDA $CUDA_version & cuDNN $CUDNN_version libraries..."
  export CUDA_HOME=$CUDA_DIR_OPT
  export PATH=$CUDA_DIR_OPT/bin:$PATH
  export LD_LIBRARY_PATH=$CUDA_DIR_OPT/cudnn/$CUDNN_version/lib64:$CUDA_DIR_OPT/lib64:$LD_LIBRARY_PATH
  export CPATH=$CUDA_DIR_OPT/cudnn/$CUDNN_version/include:$CPATH
else
  echo "Warning: CUDA directory $CUDA_DIR_OPT not found. Falling back to default system paths."
fi

# 3. Enable Hugging Face Offline Mode (forces loading local cache without network checks)
export TRANSFORMERS_OFFLINE=1
export HF_HUB_OFFLINE=1

# 4. Activate Virtual Environment
if [ -d "venv" ]; then
  source venv/bin/activate
elif [ -d "../venv" ]; then
  source ../venv/bin/activate
else
  echo "Warning: Virtual environment 'venv' not found. Running with global python."
fi

# 4. Ensure target directories exist
mkdir -p data/chunks logs

# ------------------------------------------------------------------------------
# Dynamic File Mapping & Script Execution
# ------------------------------------------------------------------------------
# Map the Task ID to a two-digit zero-padded string (e.g. 1 -> "01")
CHUNK_ID=$(printf "%02d" $SLURM_ARRAY_TASK_ID)

# Define paths aligned with your cluster_computing workspace layout:
# 'chunks' directory resides inside the 'data' directory.
INPUT_XML="data/chunks/_SUBTITLES_part_${CHUNK_ID}.xml"
OUTPUT_CONLLU="data/chunks/_SUBTITLES_part_${CHUNK_ID}.conllu"

echo "Input XML Path:  $INPUT_XML"
echo "Output CoNLL-U:  $OUTPUT_CONLLU"

if [ ! -f "$INPUT_XML" ]; then
    echo "Error: Subtitle chunk $INPUT_XML not found!"
    exit 1
fi

# Run the python script using the activated venv python
# We pass --gpu to instruct Trankit to leverage PyTorch CUDA on this GPU node
python scripts/run_trankit_intercorp.py \
    --input "$INPUT_XML" \
    --output "$OUTPUT_CONLLU" \
    --gpu

echo "=================================================="
echo "Task $SLURM_ARRAY_TASK_ID completed at $(date)"
echo "=================================================="

