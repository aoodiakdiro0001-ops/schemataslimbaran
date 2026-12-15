# SchemaTaxSlimBaran - cut the token tax of MCP

**Three levers on the biggest hidden bill in agent work: route only the tools the task needs, slim huge JSON tool output, and stop the loop when the budget is gone.**

```bash
python3 schemataslim.py estimate tools.json
python3 schemataslim.py route tools.json --task "read a file" --max-tools 5
python3 schemataslim.py slim response.json --keep id,total --max-array 5
python3 schemataslim.py guard --budget-usd 1.0 --price-per-1k 0.003 -- my_agent.sh
python3 schemataslim.py demo
```

Python 3.8+ standard library only. Fully local.

## The problem it solves

Every MCP tool definition is re-sent on every request: twenty or thirty tools is thousands of tokens before the agent reads anything. Tool output then dominates the rest, and re-sending the growing history makes the bill grow faster than linearly. This tool attacks all three: fewer schemas in context, smaller results, and a hard budget stop.

## What you get

- **`estimate <tools.json>`** - tokens per tool definition and the total every request pays (`--json` for machines).
- **`route <tools.json> --task "..."`** - keyword scoring (with a boost for matches in the tool name) keeps only the top `--max-tools` definitions and prints a valid `tools/list` JSON. It always caps, even when nothing scores.
- **`slim <response.json>`** - drops empty fields, truncates long strings and arrays, preserves the fields you list with `--keep`, and adds a `_slim` block with what was truncated (`--out` writes a file).
- **`guard -- <command>`** - a budget circuit breaker: each call estimates the output tokens, adds the cost to a local state file, and **refuses to run once the budget is spent** (exit 3). `--reset` closes and clears the circuit; `--timeout` kills a hung child.
- **`demo`** - the whole story in one command.

## Proof from this build

```
$ python3 schemataslim.py demo
tools: 8 · full schema ≈ 348 tokens · routed to 3 ≈ 126 tokens (-64%)
  read_file      score=8
  run_tests      score=7
  write_file     score=4
response: 18585 -> 1879 bytes (-90%) · arrays=1 strings=5 dropped=1
```

**13/13 unit tests pass** (`python3 -m unittest discover -s tests -v`): token approximation, both tools.json shapes, relevant-tool routing, hard cap, slimming rules, `--keep`, `_slim` stats, the circuit opening, running and recording, reset, route JSON output, slim to file, and the demo.

## What's in the ZIP

`schemataslim.py` (single file, stdlib only), the 13-test suite, README and MIT LICENSE.

## Requirements

Python 3.8+ standard library only. No network, no account.

## Honest scope

- Token counts are an approximation (~4 characters per token), not a tokenizer. Use them for relative savings.
- Routing is keyword scoring, not embeddings: good for clear tasks, weaker for vague ones. It always caps to protect the budget.
- Slimming can drop a field you needed - use `--keep` and read `_slim`.
- `guard` estimates cost from the child's stdout and the price you provide; it is a budget guard, not provider billing.

---

# العربية - SchemaTaxSlimBaran

**ثلاثة مقابض على أكبر فاتورة خفية في عمل الوكلاء: وجّه فقط أدوات المهمة الحالية، واضغط مخرجات الأدوات الضخمة، وأوقف الحلقة عند نفاد الميزانية.**

- **`estimate`**: كم توكناً تكلّف كل أداة في كل طلب.
- **`route`**: يحتفظ بأعلى `--max-tools` أداة ملاءمةً للمهمة (تقييم كلمات مفتاحية مع تعزيز لاسم الأداة) ويطبع `tools/list` صالحاً.
- **`slim`**: يحذف الحقول الفارغة ويقصّ النصوص والمصفوفات ويحفظ حقولك عبر `--keep`، ويضيف كتلة `_slim` بما تم قصّه.
- **`guard`**: قاطع دائرة بميزانية — يقدّر تكلفة كل استدعاء ويتراكم في ملف حالة محلي، و**يرفض التنفيذ عند استنفاد الميزانية** (خروج 3)، مع `--reset` و`--timeout`.
- **13/13 اختباراً ناجحاً** · Python 3.8+ والمكتبة المعيارية فقط · بلا شبكة.
- **النطاق بصدق:** عدّ التوكنات تقديري (~4 أحرف/توكن)، والتوجيه بالكلمات لا بالـembeddings، والضغط قد يحذف حقلاً تحتاجه فاستخدم `--keep`، و`guard` حارس ميزانية تقديري وليس فاتورة المزوّد.

---

**Support:** bug fixes free for one year - 📧 baranavisat@gmail.com · ☎️ / WhatsApp +90 531 326 37 22 · wa.me/905313263722
BTC: bc1q8dhtdrndxsl70e97t8grydfe6pjue37zrhzf6c · USDT-TRC20: TLWdTjqqogkXNEXGiPWsGdjFP6ioycxeWW

**License:** MIT © 2026 Baran Avisat - free to use, modify and redistribute with the copyright notice kept.

**Tags:** mcp, tokens, context-engineering, ai-agents, cost-optimization, schema, json, lazy-loading, circuit-breaker, python, cli
