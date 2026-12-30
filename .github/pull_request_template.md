## Summary

<!-- What does this PR change and why? -->

## Type of change

- [ ] Bug fix
- [ ] New feature / improvement
- [ ] Documentation
- [ ] CI / tooling / repository maintenance
- [ ] Refactor / performance

## Verification

<!-- List commands run and results. Mark N/A where not applicable. -->

- [ ] C++ build: `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --parallel 4`
- [ ] C++ tests: `./build/maxxen_fusion_tests && ./build/maxxen_config_uci_tests && ./build/maxxen_supervisor_tests`
- [ ] Python checks: `python tests/test_update_stockfish_dev.py`, `python tests/test_run_sprt_llr.py`, `python tests/test_run_sprt_config.py`
- [ ] Docs and relative links updated if behavior, configs, or automation changed

## Protected baselines

- [ ] `config/maxxen.toml`, `config/maxxen_gpu.toml`, `config/maxxen_sf.toml`, `config/maxxen_sf_dev.toml`, `config/baselines.lock`, and deployed ranker models are unchanged (or the change is explicitly justified, disclosed, and re-locked).

## Notes for reviewers

<!-- Risks, disclosures (engine versions/resources), AI assistance, follow-ups. -->
