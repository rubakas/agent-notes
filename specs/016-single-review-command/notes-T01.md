# T01 note: engine preserved in the branch

Unedited byte copies from the hand-maintained source (paths relative to that source). Each copy's SHA-256 equals its source's; the check ran with `shasum -a 256` on both sides.

| Source | Copy | SHA-256 |
|---|---|---|
| `skills/branch-review/engine/build.mjs` | `agent_notes/data/skills/review/engine/build.mjs` | `2729556076c5ba52ce0eff44dfe04844d626b17471f0fd0e31097fe3a3bdae69` |
| `skills/branch-review/engine/review-engine.template.js` | `agent_notes/data/skills/review/engine/review.template.js` | `d1fac78dc5472cd8e3ecd478e6885355de4a0b5e271287873d8d62fa15f0d34b` |
| `workflows/review.js` | `agent_notes/data/skills/review/engine/review.js` | `5e336b3c6153d0a4e7efaadd6b92099ae9c8db9a4842ef3ec671b3cf1accc6e6` |
| `skills/branch-review/scripts/capture.mjs` | `agent_notes/data/skills/review/scripts/capture.mjs` | `073efeefae8f8e7eaed4e91250f37cb6eac2f0fa877d7c89c89592e0b95cea48` |
| `skills/branch-review/scripts/check.mjs` | `agent_notes/data/skills/review/scripts/check.mjs` | `a3444004560fa462a3a009d3514a42239e6e2333d54ba1d3d6880d356bc8ee26` |
| `skills/branch-review/scripts/lib/reviewCapture.mjs` | `agent_notes/data/skills/review/scripts/lib/reviewCapture.mjs` | `f0a183ff659cb103546c6bfc99098babc87a13d89201975c2267fc7849998e41` |
| `skills/branch-review/scripts/lib/credentialPatterns.mjs` | `agent_notes/data/skills/review/scripts/lib/credentialPatterns.mjs` | `340439cac873c98220a6b09e9d4f6b2799002780368aa984de65e010aac86f86` |
| `skills/pr-review/scripts/state.mjs` | `agent_notes/data/skills/review/scripts/pr/state.mjs` | `69e81db537c0b4414ef6e4ee4f55947ea44fd16902e64d3d444e8a483dad67e0` |
| `skills/pr-review/scripts/comments-digest.mjs` | `agent_notes/data/skills/review/scripts/pr/comments-digest.mjs` | `e9b4c30ecd65447fa722ba5618a6d34fe045a839ba4fe95ca802da8c939465d0` |
| `skills/pr-review/scripts/run-checks.sh` | `agent_notes/data/skills/review/scripts/pr/run-checks.sh` | `dcf9d85642f4f21e753881e56dd5b710b840186fbf40d97fe2ca26046185fc62` |
| `skills/pr-review/scripts/in-worktree.sh` | `agent_notes/data/skills/review/scripts/pr/in-worktree.sh` | `c21636b50cf5d6dedef660f8d298c818f88aa504af4f82a7531b7543cea843c2` |
| `skills/standards-review/SMELLS.md` | `agent_notes/data/skills/review/SMELLS.md` | `1c85d5cc549cc737bdca7e0bb9fd0cf74a8eaf7a21b213f62c3a87914d45115f` |
| `skills/branch-review/tests/fixtures/agent-flows-review-engine@d746331.js` | `tests/node/review/fixtures/agent-flows-review-engine@d746331.js` | `3a470578bd48d63ea7055a3cbc1c6ba39892c5917554979881db1d49108d9a22` |
| `skills/branch-review/references/prompts/brief.md` | `agent_notes/data/skills/review/references/prompts/brief.md` | `d6ee01b12d2ec9c885bf7dac985f230e3affa744e1d51a3508dccd04161e4584` |
| `skills/branch-review/references/prompts/correctness.md` | `agent_notes/data/skills/review/references/prompts/correctness.md` | `ad7480217e975821b18c10f9a5c7ebedd6c1a2fd5d452ae615696e19c89b89a4` |
| `skills/branch-review/references/prompts/delivery.md` | `agent_notes/data/skills/review/references/prompts/delivery.md` | `2c0372f3428ad801bc79720a14e3795e13ae4c32740e77745dd911cba3460ff6` |
| `skills/branch-review/references/prompts/falsifiability.md` | `agent_notes/data/skills/review/references/prompts/falsifiability.md` | `df024d92e90184813535fb5d86a553d694591563893269d124b95922c9de0ce9` |
| `skills/branch-review/references/prompts/radius.md` | `agent_notes/data/skills/review/references/prompts/radius.md` | `fd42c770456e7608aa9f1c3b51f7106d0aefb5de35b52311923a4c2523de1ba0` |
| `skills/branch-review/references/prompts/security.md` | `agent_notes/data/skills/review/references/prompts/security.md` | `4a9db9696ec58e33ffd025ac5e04166d4bd8ffe508720a718066df4b13ef0a33` |
| `skills/branch-review/references/prompts/synthesis.md` | `agent_notes/data/skills/review/references/prompts/synthesis.md` | `e84c7115f394de929ce90b6c8baefb6b4c7231016759e6f4a768bd4a617f187c` |
| `skills/branch-review/references/prompts/verify.md` | `agent_notes/data/skills/review/references/prompts/verify.md` | `44741b2ba574ac3a66f82293725dc0c9c3d3a32dfa9b7db4c3abf304ee65b5ed` |
| `skills/branch-review/references/schemas/delivery.json` | `agent_notes/data/skills/review/references/schemas/delivery.json` | `f913d33f9089fb43b8a1d5db8fdd2189378c11587873d5b7809b517a9d64019f` |
| `skills/branch-review/references/schemas/findings.json` | `agent_notes/data/skills/review/references/schemas/findings.json` | `3879abc9bc44d3c6cd630faf9cc5bd12f6fca3d9c4c1b87452af4b5b34b7ecd3` |
| `skills/branch-review/tests/build.test.mjs` | `tests/node/review/build.test.mjs` | `49d7bf2f3b3b2eddd804ecb5cd6e3461e5676bce02296ed83e215b27d69858ac` |
| `skills/branch-review/tests/capture.test.mjs` | `tests/node/review/capture.test.mjs` | `8550ff79e0dc22c86a31518de3348d66d11e2e4b8ad59241e5e1a97f5c644a5f` |
| `skills/branch-review/tests/captureCore.test.mjs` | `tests/node/review/captureCore.test.mjs` | `1299aba94c47a5850b4bb0a0640b7762a0f68c5c1d43a625920302fd7496cfeb` |
| `skills/branch-review/tests/captureHostile.test.mjs` | `tests/node/review/captureHostile.test.mjs` | `a411e1b38f18209ca58c5e0561f8ad5ba26840a19bff87022b438844f94dc9f7` |
| `skills/branch-review/tests/equivalence.test.mjs` | `tests/node/review/equivalence.test.mjs` | `eba1dae875e67b6acccebc1cd574edcdc97af6cb0f6bf409473eb640a16b6030` |
| `skills/branch-review/tests/rules.test.mjs` | `tests/node/review/rules.test.mjs` | `bc3f6e142f582727cf905877d5b41f8582ccecde82cb5d0d85fa9ff7a75e21b0` |
| `skills/branch-review/tests/symlink.test.mjs` | `tests/node/review/symlink.test.mjs` | `13523af5369a1f1ea07be8281eaa80af50be663d1816d0811cccdc192f09ff25` |
| `skills/branch-review/tests/verdict.test.mjs` | `tests/node/review/verdict.test.mjs` | `ae5150de071dab3f62462cbac9323fb9424f7d0d5c2adcaa4db8896e216788e6` |
| `skills/pr-review/tests/state.test.mjs` | `tests/node/review/state.test.mjs` | `f6153b221c5978775bda5ad2e181c799936dd6cde44f665971c5443decdc57d1` |
| `skills/pr-review/tests/scripts.test.mjs` | `tests/node/review/scripts.test.mjs` | `1833eda41bb3d4f9c73d0b666e8bb3e017167c2344ba74ce9959fa910484f917` |

Not copied in this ticket (written by later tickets): the five source SKILL.md files, which are merged and generalised, and `agents/review-step.md` (T04). Source SHA-256 of `agents/review-step.md`: `66db1272bfdd029b495591d444806c2a6848204689c831fa6f30afdf341eb0af`.

`skills/pr-review/repos/` was not opened, listed or copied. No copy of it exists under `agent_notes/`.

Findings: `SMELLS.md` is byte-identical to `agent_notes/data/skills/code-review/SMELLS.md` (`cmp`). The copies were searched for repository-specific names; the test files use only placeholder owners and repositories. This commit has no `SKILL.md` yet, so `tests/plugins/test_skills.py::test_skill_md_exists[review]` fails until the next commit.
