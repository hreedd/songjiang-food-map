const fs = require("fs");
const code = fs.readFileSync("data.js", "utf8");
const R = JSON.parse(code.match(/const RESTAURANTS = ([\s\S]*?);\s*$/)[1]);
const tao = R.find((x) => x.name.includes("涛哥"));
const jiu = R.find((x) => x.name.includes("玖号"));
console.log("涛哥 mine =", tao.mine, "(应为 5)");
console.log("玖号 mine =", jiu.mine, "(应为 4)");
console.log("无评分店 mine =", R.find((x) => x.name.includes("HIKARI")).mine, "(应为 0)");
