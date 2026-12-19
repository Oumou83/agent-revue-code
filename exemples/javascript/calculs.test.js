const test = require("node:test");
const assert = require("node:assert");
const { calculerSomme } = require("./calculs");

test("somme de trois nombres", () => {
  assert.strictEqual(calculerSomme([1, 2, 3]), 6);
});

test("somme d'une liste vide", () => {
  assert.strictEqual(calculerSomme([]), 0);
});
