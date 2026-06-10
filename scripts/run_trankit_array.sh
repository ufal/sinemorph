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

# Create a Job Array for indices 0-7 (8 target Intercorp XML files)
# We throttle the array with %4 to limit the number of parallel tasks to 4.
#SBATCH --array=0-7%4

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

# 5. Ensure target directories exist
mkdir -p logs

# ------------------------------------------------------------------------------
# Dynamic File Mapping & Script Execution
# ------------------------------------------------------------------------------
# List of target files to process in the array
FILES=(
  "data/chunks/_SYNDICATE_2017.zh-00.xml"
  "data/chunks/_SYNDICATE_2018.zh-00.xml"
  "data/chunks/_SYNDICATE_2019.zh-00.xml"
  "data/chunks/_SYNDICATE_2020.zh-00.xml"
  "data/chunks/_SYNDICATE_2021.zh-00.xml"
  "data/chunks/jen-ctyri_knihy.zh-00.xml"
  "data/chunks/ju-dva_liangy_ryzoveho.zh-00.xml"
  "data/chunks/su-manzelky_a_konkubin.zh-00.xml"
)

# Map the Task ID to the corresponding input file
INPUT_XML="${FILES[$SLURM_ARRAY_TASK_ID]}"

# Determine output CoNLL-U path in the same directory as the input XML
OUTPUT_CONLLU="${INPUT_XML%.xml}.conllu"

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

