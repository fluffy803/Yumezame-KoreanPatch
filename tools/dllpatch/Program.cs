// dllpatch <원본 Assembly-CSharp.dll> <출력 DLL> <Managed 폴더> <규칙.json>
//   규칙: [{"type": 클래스, "id": 원문 sha1 앞 10자리, "new": 번역}]  원문은 저장소에 두지 않고 해시로 찾는다. 하나라도 못 찾으면 종료 코드 1
using System.Security.Cryptography; using System.Text; using System.Text.Json;
using Mono.Cecil; using Mono.Cecil.Cil;

Console.OutputEncoding = Encoding.UTF8;
var rs = new DefaultAssemblyResolver(); rs.AddSearchDirectory(args[2]);
var asm = AssemblyDefinition.ReadAssembly(args[0], new ReaderParameters { AssemblyResolver = rs, ReadingMode = ReadingMode.Immediate });
var M = asm.MainModule;
string Id(string s) => Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(s.Replace("\n", "\\n")))).ToLowerInvariant()[..10];
bool Is(Instruction i, int v) => (i.OpCode == OpCodes.Ldc_I4 || i.OpCode == OpCodes.Ldc_I4_S) && Convert.ToInt32(i.Operand) == v;

// 1) 코드에 든 화면 문구
var rules = JsonSerializer.Deserialize<List<Rule>>(File.ReadAllText(args[3]), new JsonSerializerOptions { PropertyNameCaseInsensitive = true })!;
var hit = rules.ToDictionary(r => r, r => 0);
foreach (var t in M.GetTypes())
{
    var app = rules.Where(r => t.FullName == r.Type || t.FullName.StartsWith(r.Type + "/")).ToDictionary(r => r.Id);
    if (app.Count == 0) continue;
    Rule? Find(object? v) { if (v is string s && app.TryGetValue(Id(s), out var r)) { hit[r]++; return r; } return null; }
    foreach (var f in t.Fields) if (f.HasConstant && Find(f.Constant) is { } r1) f.Constant = r1.New;
    foreach (var m in t.Methods)
    {
        foreach (var p in m.Parameters) if (p.HasConstant && Find(p.Constant) is { } r2) p.Constant = r2.New;
        if (m.HasBody) foreach (var i in m.Body.Instructions) if (i.OpCode == OpCodes.Ldstr && Find(i.Operand) is { } r3) i.Operand = r3.New;
    }
}

// 2) 대사 출력: ',' '.' 에서도 '。' 처럼 입을 멈춘다
foreach (var tn in new[] { "OutputText", "SameOutputText", "SimpleOutputText" })
{
    var m = M.GetType(tn).Methods.Single(x => x.Name == "OutputChar"); var I = m.Body.Instructions;
    var dot = I.Single(i => Is(i, 0x3002)); var target = (Instruction)dot.Next.Operand; var ld = dot.Previous;
    var at = I.First(i => i.OpCode == ld.OpCode && Equals(i.Operand, ld.Operand) && i.Next.OpCode.Name.StartsWith("ldc.i4") && i.Next.Next.OpCode.Name.StartsWith("bgt.un"));
    var p = m.Body.GetILProcessor(); Instruction Ld() => ld.Operand is VariableDefinition v ? p.Create(ld.OpCode, v) : p.Create(ld.OpCode);
    foreach (var x in new[] { p.Create(OpCodes.Ldc_I4, (int)','), p.Create(OpCodes.Beq, target), Ld(), p.Create(OpCodes.Ldc_I4, (int)'.'), p.Create(OpCodes.Beq, target), Ld() }) { p.InsertAfter(at, x); at = x; }
}

// 3) 찍힌 것 목록: 오른쪽 칸을 13 옮긴 만큼(build.py) 커서도 89 → 102
var cur = M.GetType("DreamUIManager").Methods.Single(x => x.Name == "SetExplainMove").Body.Instructions.Single(i => Is(i, 89));
cur.OpCode = OpCodes.Ldc_I4; cur.Operand = 102;

asm.Write(args[1]);
var miss = hit.Where(h => h.Value == 0).Select(h => $"{h.Key.Type}:{h.Key.Id}").ToList();
Console.WriteLine($"DLL 문구 {rules.Count - miss.Count}/{rules.Count}" + (miss.Count > 0 ? " 못 찾음: " + string.Join(", ", miss) : ""));
return miss.Count > 0 ? 1 : 0;

class Rule { public string Type { get; set; } = ""; public string Id { get; set; } = ""; public string New { get; set; } = ""; }
