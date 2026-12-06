# Duplicate-delivery test templates (IDEM-G: in-process fakes only)

Adapt these to the repo's test framework and the handler's real signature. Each test asserts three things:
1. The same key, delivered twice in sequence, gives one effect and identical responses.
2. The same key, delivered twice concurrently, gives one effect.
3. Two different keys give two effects.

If the handler can't take a fake (its DB client or provider is hard-wired), say so, and make injecting a fake the first fix. A test against a real database is IDEM-T and needs exact authorization.

## TypeScript (vitest / jest)

```ts
import { describe, it, expect } from "vitest"; // or jest globals
import { makeHandler } from "../src/webhooks/payment";

function fakes() {
  const effects: string[] = [];
  const keys = new Map<string, unknown>();
  return {
    effects,
    store: {                                   // models "unique insert + stored response"
      async claim(k: string) { if (keys.has(k)) return false; keys.set(k, null); return true; },
      async load(k: string) { return keys.get(k); },
      async save(k: string, r: unknown) { keys.set(k, r); },
    },
    charge: async (id: string) => { effects.push(id); return { ok: true, id }; },
  };
}

describe("duplicate delivery", () => {
  it("same key twice -> one effect, same response", async () => {
    const f = fakes(); const h = makeHandler(f);
    const a = await h({ key: "k1", orderId: "o1" });
    const b = await h({ key: "k1", orderId: "o1" });
    expect(f.effects).toHaveLength(1); expect(b).toEqual(a);
  });
  it("same key concurrently -> one effect", async () => {
    const f = fakes(); const h = makeHandler(f);
    await Promise.allSettled([h({ key: "k1", orderId: "o1" }), h({ key: "k1", orderId: "o1" })]);
    expect(f.effects).toHaveLength(1);
  });
  it("different keys -> two effects", async () => {
    const f = fakes(); const h = makeHandler(f);
    await h({ key: "k1", orderId: "o1" }); await h({ key: "k2", orderId: "o2" });
    expect(f.effects).toHaveLength(2);
  });
});
```

## Python (pytest)

```python
import asyncio
from app.webhooks import make_handler

class Fakes:
    def __init__(self):
        self.effects, self.keys = [], {}
    async def claim(self, k):
        if k in self.keys: return False
        self.keys[k] = None; return True
    async def load(self, k): return self.keys[k]
    async def save(self, k, r): self.keys[k] = r
    async def charge(self, order_id):
        self.effects.append(order_id); return {"ok": True, "id": order_id}

def test_same_key_twice_one_effect():
    f = Fakes(); h = make_handler(f)
    a = asyncio.run(h(key="k1", order_id="o1")); b = asyncio.run(h(key="k1", order_id="o1"))
    assert len(f.effects) == 1 and a == b

def test_same_key_concurrent_one_effect():
    f = Fakes(); h = make_handler(f)
    async def both():
        await asyncio.gather(h(key="k1", order_id="o1"), h(key="k1", order_id="o1"), return_exceptions=True)
    asyncio.run(both())
    assert len(f.effects) == 1

def test_different_keys_two_effects():
    f = Fakes(); h = make_handler(f)
    asyncio.run(h(key="k1", order_id="o1")); asyncio.run(h(key="k2", order_id="o2"))
    assert len(f.effects) == 2
```

## Go (testing)

```go
func TestDuplicateDelivery(t *testing.T) {
	f := newFakes() // effects slice guarded by a mutex; claim() is atomic
	h := NewHandler(f)
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); _, _ = h.Handle(ctx, Req{Key: "k1", OrderID: "o1"}) }()
	}
	wg.Wait()
	if got := f.EffectCount(); got != 1 {
		t.Fatalf("effects = %d, want 1", got)
	}
}
```

The concurrent tests only prove something if the fake's `claim` is atomic, the way a unique insert is. A fake that checks and then sets across an `await` reproduces the very race the test is meant to catch. Keep `claim` free of `await`s between the check and the set.
