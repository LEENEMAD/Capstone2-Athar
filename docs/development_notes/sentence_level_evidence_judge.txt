ATHAR Phase 5 — candidate literature evidence judge patch

Files in this archive:
  src/phase5/verify.py
  src/phase5/prompts.py

Changes:
- For atomic "literature" claims only, Python extracts candidate source sentences from cited abstracts and verifies that they occur in the source.
- The LLM decides scientific support using drug/population/outcome/direction fields; the LLM no longer needs to copy quotes for these claims.
- Hypothesis and other claim pathways retain their pre-existing validation pathway and confidence constraints.
- No change to trained ranking model or official evaluation data.

Important limitations:
- Sentence segmentation and overlap ranking are heuristics; relevant multi-sentence evidence can be missed.
- A sentence can contain the right drug and outcome without proving the relationship, so LLM semantic judging remains necessary.
- The model can still misjudge evidence; broader benchmark/regression testing is required.
- A no_support result should not be interpreted as absence of all relevant literature.

Apply from ATHAR project root after making backups:
  copy src\phase5\verify.py experiments\losartan_obesity_test\verify_before_sentence_judge.py
  copy src\phase5\prompts.py experiments\losartan_obesity_test\prompts_before_sentence_judge.py
  (Extract the two files to their indicated locations.)
  python -m py_compile src\phase5\verify.py src\phase5\prompts.py
  .venv\Scripts\python.exe -m pytest tests\test_phase5.py tests\test_source_aware_guards.py -q > phase5_test_log.txt 2>&1
  type phase5_test_log.txt

Do not overwrite the previous enhanced_phase5_results; run any next experiment with a fresh --out path.
