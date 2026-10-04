#!/bin/zsh
# Step 4 experiment queue: fast runs first, R-GCN 100 epochs last.
cd /Users/leenemad/Desktop/ATHAR
run() { name=$1; shift; echo "$(date '+%H:%M') START $name"; .venv/bin/python -u -m src.models.train "$@" > experiments/$name.log 2>&1; echo "$(date '+%H:%M') END $name (exit $?)"; }
run distmult_score_001      --model distmult --variant score_001
run distmult_full           --model distmult --variant full
run distmult_score_005_s43  --model distmult --variant score_005 --seed 43
run distmult_score_005_s44  --model distmult --variant score_005 --seed 44
run rgcn_score_005_e100     --model rgcn --variant score_005 --steps-per-epoch 500 --epochs 100
