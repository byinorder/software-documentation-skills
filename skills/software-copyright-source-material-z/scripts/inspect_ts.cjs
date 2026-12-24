// 仅解析 JS/TS 语法；不读取项目配置或求值表达式。
const fs = require("node:fs");
const ts = require(process.argv[2]);
function inspect(path) {
  try {
    const text = fs.readFileSync(path,"utf8");
    const src = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true);
    if (src.parseDiagnostics.length) return {status:"parse_error"};
    const functions = [], top = {calls:new Set(), branches:0};
    const line = pos => src.getLineAndCharacterOfPosition(pos).line+1;
    function walk(n, owner) {
      if (ts.isFunctionLike(n) && n.body) {
        const id = n.name || n.parent.name;
        const name = id && ts.isIdentifier(id) ? id.text : "<anonymous>";
        const fn = {name, start:line(n.getStart(src)), end:line(n.end), calls:new Set(),
                    branches:0, returns:0, literal_returns:0};
        functions.push(fn);
        if (ts.isArrowFunction(n) && !ts.isBlock(n.body)) tally(n.body,fn);
        walk(n.body,fn);
        fn.calls = Array.from(fn.calls).sort();
        return;
      }
      if (ts.isCallExpression(n)) {
        const x = n.expression;
        if (ts.isIdentifier(x)) owner.calls.add(x.text);
        if (ts.isPropertyAccessExpression(x) && ts.isIdentifier(x.name)) owner.calls.add(x.name.text);
      }
      if (ts.isIfStatement(n) || ts.isSwitchStatement(n) || ts.isConditionalExpression(n) ||
          ts.isTryStatement(n) || ts.isIterationStatement(n, false)) owner.branches++;
      if (ts.isReturnStatement(n) && owner !== top) tally(n.expression,owner);
      ts.forEachChild(n,c=>walk(c,owner));
    }
    function tally(expr,fn) {
      fn.returns++;
      if(expr && (ts.isLiteralExpression(expr) ||
          [ts.SyntaxKind.TrueKeyword, ts.SyntaxKind.FalseKeyword, ts.SyntaxKind.NullKeyword].includes(expr.kind)))
        fn.literal_returns++;
    }
    walk(src,top);
    return {status:"typescript_ast",functions,module_calls:[...top.calls].sort()};
  } catch { return {status:"parse_error"}; }
}
process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0,"utf8")).map(inspect)));
