// Lower inert Rolldown syntax data to the checked ASG1 graph. There is no
// scripting runtime here. Unsupported syntax never becomes executable text.
#include "scene_backend.hpp"
#include "scene_render.hpp"
#include <algorithm>
#include <cmath>
#include <set>
#include <numbers>

namespace anpm::scene {
namespace {
using namespace std;
using J = json;
using Env = map<string, J>;
bool scalar(const J &v) {
    return v.is_number() && isfinite(v.get<double>()) && abs(v.get<double>()) <= 9007199254740991.0;
}
int reference_id(const J &v) { return v.is_object() && v.contains("@") ? v.at("@").get<int>() : -1; }
bool ident(string_view name) {
    if (name.empty() || name.size() > 48 || isdigit((unsigned char)name[0]))
        return false;
    for (unsigned char c : name)
        if (!(isalnum(c) || c == '_' || c == '$'))
            return false;
    return true;
}
string name(const J &n) {
    require(n.at("type") == "Identifier" && ident(n.at("name").get<string>()), "Invalid identifier");
    return n.at("name");
}
pair<string, string> path(const J &n) {
    if (n.at("type") == "Identifier")
        return {name(n), ""};
    require(n.at("type") == "MemberExpression" && !n.value("computed", false) && !n.value("optional", false),
            "Unsupported member operation");
    auto [field, key] = path(n.at("object"));
    return {field, key + (key.empty() ? "" : ".") + name(n.at("property"))};
}
struct Compiler {
    J nodes = J::array();
    Env env;
    map<string, const J *> functions;
    set<string> stack;
    const J *body = nullptr;
    int work = 0;
    void step() { require(++work <= 25000, "Evaluation budget exceeded"); }
    J add(string op, J args) {
        require(nodes.size() < 1200 && args.size() <= 33, "Graph budget exceeded");
        nodes.push_back({{"op", op}, {"args", args}});
        return J{{"@", nodes.size() - 1}};
    }
    J args(const J &n) {
        J values = J::array();
        for (auto &item : n.at("arguments"))
            values.push_back(expr(item));
        return values;
    }
    J expr(const J &n) {
        step();
        string kind = n.at("type");
        if (kind == "Identifier")
            return env.at(name(n));
        if (kind == "Literal") {
            auto v = n.at("value");
            require(scalar(v) || v.is_boolean(), "Finite scalar literal required");
            return v;
        }
        if (kind == "ArrayExpression") {
            const auto &v = n.at("elements");
            require(v.size() <= 64, "Array budget exceeded");
            J r = J::array();
            for (const auto &x : v) {
                auto row = expr(x);
                if (row.is_array())
                    require(row.size() <= 12 && all_of(row.begin(), row.end(), scalar),
                            "Invalid coordinate row");
                else if (row.is_object() && row.contains(":")) {
                    for (auto &pair : row.at(":"))
                        require(scalar(pair[1]), "Invalid record array");
                } else
                    require(scalar(row), "Constant array required");
                r.push_back(row);
            }
            return r;
        }
        if (kind == "ObjectExpression") {
            const auto &list = n.at("properties");
            require(list.size() <= 24, "Field limit");
            J fields = J::array();
            set<string> seen;
            for (auto &p : list) {
                require(p.at("type") == "Property" && p.at("kind") == "init" &&
                            !p.at("computed").get<bool>() && !p.at("method").get<bool>(),
                        "Simple properties only");
                const auto &k = p.at("key");
                string key = k.at("type") == "Literal" ? k.at("value").get<string>() : name(k);
                require(ident(key) && key != "constructor" && key != "prototype" && key != "__proto__" &&
                            seen.insert(key).second,
                        "Invalid material key");
                auto val = expr(p.at("value"));
                require(scalar(val) || val.is_boolean() || reference_id(val) >= 0,
                        "Unsupported nested object");
                fields.push_back(J::array({key, val}));
            }
            return J{{":", fields}};
        }
        if (kind == "MemberExpression") {
            if (n.value("computed", false)) {
                auto seq = expr(n.at("object")), idx = expr(n.at("property"));
                require(seq.is_array() && scalar(idx) && idx >= 0 && idx < seq.size() &&
                            idx.get<double>() == trunc(idx.get<double>()),
                        "Invalid coordinate index");
                return seq.at(idx.get<size_t>());
            }
            auto [root, key] = path(n);
            if (root == "Math" && key == "PI")
                return numbers::pi;
            for (auto &item : env.at(root).at(":"))
                if (item[0] == key && scalar(item[1]))
                    return item[1];
            throw runtime_error("Unknown record field");
        }
        if (kind == "ConditionalExpression") {
            auto test = expr(n.at("test"));
            require(scalar(test) || test.is_boolean(), "Expected scalar expression");
            return expr(n.at((test.is_boolean() ? test.get<bool>() : test.get<double>() != 0) ? "consequent"
                                                                                              : "alternate"));
        }
        if (kind == "CallExpression" && !n.value("optional", false)) {
            if (n.at("callee").at("type") == "Identifier")
                return helper(n, true);
            auto [owner, method] = path(n.at("callee"));
            require(method == "clone" && n.at("arguments").empty(), "Dynamic scene calls cannot be learned");
            int source = reference_id(env.at(owner));
            require(source >= 0 && nodes.at(source).at("op") == "Mesh", "Mesh clone required");
            auto result = add("Mesh", nodes[source]["args"]);
            const int end = reference_id(result);
            for (int i = source + 1; i < end; i++) {
                auto a = nodes[i].at("args");
                if (a.empty() || reference_id(a[0]) != source)
                    continue;
                string op = nodes[i].at("op");
                require(op != "add" && op != "lookAt", "Unsupported cloned state");
                a[0] = result;
                add(op, a);
            }
            return result;
        }
        if (kind == "NewExpression") {
            auto [root, operation] = path(n.at("callee"));
            require(root == "THREE" && ident(operation) && isupper((unsigned char)operation[0]),
                    "Only Three.js constructors");
            return add(operation, args(n));
        }
        if (kind == "UnaryExpression") {
            auto v = expr(n.at("argument"));
            string op = n.at("operator");
            require(scalar(v) && (op == "+" || op == "-"), "Unsupported unary operation");
            return op == "+" ? v : J(-v.get<double>());
        }
        if (kind == "BinaryExpression") {
            auto a = expr(n.at("left")), b = expr(n.at("right"));
            require(scalar(a) && scalar(b), "Only arithmetic on scalars");
            double x = a, y = b, z = 0;
            string op = n.at("operator");
            if (op == "===")
                return x == y;
            if (op == ">")
                return x > y;
            if (op == "+")
                z = x + y;
            else if (op == "-")
                z = x - y;
            else if (op == "*")
                z = x * y;
            else if (op == "/" && y != 0)
                z = x / y;
            else if (op == "%" && y != 0)
                z = fmod(x, y);
            else
                throw runtime_error("Unsupported arithmetic");
            require(scalar(z), "Number out of range");
            return z;
        }
        throw runtime_error("Unsupported expression " + kind);
    }
    Env globals;
    J helper(const J &n, bool needs_value) {
        auto key = name(n.at("callee"));
        require(functions.count(key) && !env.count(key) && !stack.count(key) && stack.size() < 8,
                "Unknown or recursive helper");
        const auto &fn = *functions.at(key);
        J vals = args(n);
        auto &params = fn.at("params");
        require(params.size() == vals.size() && vals.size() <= 12, "Helper arity");
        auto caller = move(env);
        env = globals;
        stack.insert(key);
        set<string> names;
        for (size_t i = 0; i < params.size(); i++) {
            string p = name(params.at(i));
            require(p != "THREE" && p != "Math" && p != key && names.insert(p).second, "Parameter shadowing");
            env[p] = vals[i];
        }
        auto &items = fn.at("body").at("body");
        bool returned = false;
        J result;
        for (const auto &item : items) {
            if (item.at("type") == "ReturnStatement" && &item == &items.back() &&
                !item.at("argument").is_null()) {
                result = expr(item.at("argument"));
                returned = true;
            } else
                stmt(item);
        }
        require(!needs_value || returned, "Missing helper result");
        stack.erase(key);
        env = move(caller);
        return result;
    }
    void loop(const vector<string> &keys, const J &rows, const J &block) {
        require(block.at("type") == "BlockStatement" && rows.is_array() && rows.size() <= 64 && !rows.empty(),
                "Bounded loop required");
        set<string> shadow;
        for (auto &stmt : block.at("body"))
            if (stmt.at("type") == "VariableDeclaration")
                for (auto &decl : stmt.at("declarations"))
                    shadow.insert(name(decl.at("id")));
        for (auto &id : keys)
            require(!functions.count(id) && id != "THREE" && id != "Math" && shadow.insert(id).second,
                    "Loop variable shadowing");
        Env outer = env;
        for (auto &row : rows) {
            step();
            env = outer;
            for (auto &k : shadow)
                env.erase(k);
            require(row.is_array() && row.size() == keys.size(), "Loop row arity");
            for (size_t i = 0; i < row.size(); i++)
                env[keys[i]] = row[i];
            for (const auto &s : block.at("body"))
                stmt(s);
        }
        env = move(outer);
    }
    void stmt(const J &s) {
        step();
        string k = s.at("type");
        if (k == "VariableDeclaration" && (s.at("kind") == "const" || s.at("kind") == "let")) {
            for (auto &d : s.at("declarations")) {
                string key = name(d.at("id"));
                require(!env.count(key) && !functions.count(key) && key != "THREE" && key != "Math",
                        "Shadowed binding");
                int before = nodes.size();
                J value = expr(d.at("init"));
                env[key] = value;
                if (reference_id(value) >= before)
                    nodes.at(reference_id(value))["label"] = key;
            }
            return;
        }
        if (k == "ForOfStatement" || k == "ForStatement") {
            bool of = k == "ForOfStatement";
            auto &init = s.at(of ? "left" : "init");
            auto &ds = init.at("declarations");
            require(init.at("type") == "VariableDeclaration" && ds.size() == 1 &&
                        (init.at("kind") == "let" || (of && init.at("kind") == "const")),
                    "Unsupported loop variable");
            auto key = name(ds[0].at("id"));
            J rows = J::array();
            if (of) {
                auto values = expr(s.at("right"));
                require(values.is_array() && !s.value("await", false), "Constant iterable required");
                for (auto &i : values)
                    rows.push_back(J::array({i}));
            } else {
                auto &test = s.at("test"), &update = s.at("update");
                require(test.at("type") == "BinaryExpression" && name(test.at("left")) == key &&
                            (test.at("operator") == "<" || test.at("operator") == "<=") &&
                            update.at("type") == "UpdateExpression" && update.at("operator") == "++" &&
                            name(update.at("argument")) == key && !env.count(key),
                        "Bounded ascending loop expected");
                auto a = expr(ds[0].at("init")), b = expr(test.at("right"));
                require(scalar(a) && scalar(b) && a.get<double>() == trunc(a.get<double>()) &&
                            b.get<double>() == trunc(b.get<double>()),
                        "Integer bounds expected");
                int64_t start = a, stop = b;
                stop += test.at("operator") == "<=";
                require(stop - start <= 64, "Loop limit");
                for (auto i = start; i < stop; i++)
                    rows.push_back(J::array({i}));
            }
            loop({key}, rows, s.at("body"));
            return;
        }
        require(k == "ExpressionStatement", "Unknown scene statement " + k);
        auto &x = s.at("expression");
        bool call = x.at("type") == "CallExpression" && !x.value("optional", false);
        require(call || (x.at("type") == "AssignmentExpression" && x.at("operator") == "="),
                "Unsupported mutation");
        if (call && x.at("callee").at("type") == "Identifier") {
            helper(x, false);
            return;
        }
        auto [object, method] = path(x.at(call ? "callee" : "left"));
        if (call && method == "forEach") {
            auto rows = env.at(object);
            require(rows.is_array() && x.at("arguments").size() == 1, "Constant rows required");
            auto &fn = x.at("arguments")[0], &params = fn.at("params");
            require(fn.at("type") == "ArrowFunctionExpression" && !fn.value("async", false) &&
                        params.size() >= 1 && params.size() <= 2 && params[0].at("type") == "ArrayPattern",
                    "Row callback required");
            vector<string> keys;
            for (auto &p : params[0].at("elements"))
                keys.push_back(name(p));
            require(!keys.empty() && keys.size() <= 12, "Row arity");
            if (params.size() == 2) {
                keys.push_back(name(params[1]));
                for (size_t i = 0; i < rows.size(); i++)
                    rows[i].push_back(i);
            }
            loop(keys, rows, fn.at("body"));
            return;
        }
        auto vals = call ? args(x) : J::array({expr(x.at("right"))});
        if (call && method == "scale.setScalar") {
            require(vals.size() == 1 && scalar(vals[0]), "Scalar scale required");
            method = "scale.set";
            vals = J::array({vals[0], vals[0], vals[0]});
        }
        const static set<string> methods = {"add",          "lookAt",    "position.set",
                                            "rotation.set", "scale.set", "shadow.mapSize.set"};
        require(methods.contains(method) == call && !method.empty() && !isupper((unsigned char)method[0]) &&
                    method != "output" && reference_id(env.at(object)) >= 0,
                "Invalid object operation");
        vals.insert(vals.begin(), env.at(object));
        add(method, vals);
    }
    J compile(const J &program) {
        auto &decl = program.at("body");
        require(decl.size() == 1 && decl[0].at("type") == "ExportNamedDeclaration",
                "Expected one named scene export");
        const auto &fn = decl[0].at("declaration");
        require(fn.at("type") == "FunctionDeclaration" && name(fn.at("id")) == "createScene" &&
                    !fn.at("async").get<bool>() && !fn.at("generator").get<bool>() &&
                    fn.at("params").size() == 1 && name(fn.at("params")[0]) == "THREE",
                "Expected createScene(THREE)");
        auto &lines = fn.at("body").at("body");
        require(!lines.empty() && lines.back().at("type") == "ReturnStatement", "Missing scene result");
        for (auto &line : lines)
            if (line.at("type") == "FunctionDeclaration") {
                auto key = name(line.at("id"));
                require(key != "THREE" && key != "Math" && !line.at("async").get<bool>() &&
                            !line.at("generator").get<bool>() && functions.emplace(key, &line).second,
                        "Unsupported local function");
            }
        for (size_t i = 0; i + 1 < lines.size(); i++)
            if (lines[i].at("type") != "FunctionDeclaration") {
                stmt(lines[i]);
                globals = env;
            }
        auto &ret = lines.back().at("argument");
        require(ret.at("type") == "ObjectExpression" && ret.at("properties").size() == 2,
                "Scene and camera required");
        map<string, J> values;
        for (auto &p : ret.at("properties")) {
            require(p.at("type") == "Property" && p.at("kind") == "init" && !p.at("computed").get<bool>() &&
                        !p.at("method").get<bool>(),
                    "Explicit return keys required");
            values[name(p.at("key"))] = expr(p.at("value"));
        }
        add("output", J::array({values.at("scene"), values.at("camera")}));
        return pack(nodes);
    }
};
} // namespace
json lower(const json &syntax) { return Compiler().compile(syntax); }
} // namespace anpm::scene
