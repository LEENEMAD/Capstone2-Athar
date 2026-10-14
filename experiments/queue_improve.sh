#!/bin/zsh
# Improvement queue: cheap extra seeds first, then one R-GCN tuning run.
cd /Users/leenemad/Desktop/ATHAR
run() { name=$1; shift; echo "$(date '+%m-%d %H:%M') START $name"; .venv/bin/python -u -m src.models.train "$@" > experiments/$name.log 2>&1; echo "$(date '+%m-%d %H:%M') END $name (exit $?)"; }
run distmult_score_005_s45 --model distmult --variant score_005 --seed 45
run distmult_score_005_s46 --model distmult --variant score_005 --seed 46
run complex_score_005_s43  --model complex  --variant score_005 --seed 43
run complex_score_005_s44  --model complex  --variant score_005 --seed 44
run rgcn_edges150k_s42     --model rgcn --variant score_005 --steps-per-epoch 500 --epochs 100 --rgcn-graph-edges 150000 --patience 6
