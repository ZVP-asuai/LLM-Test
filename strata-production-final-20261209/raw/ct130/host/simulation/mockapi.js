// Подделка API службы Strata для имитационных испытаний. Режим читается из файла при каждом запросе:
//   ok-nokey — отвечает всем без ключа; ok-key — только с верным ключом; needkey — всем, кроме верного ключа, даёт 401;
//   wrong — отвечает без ключа, но на контрольный вопрос даёт не 391;
//   needkey-after-first — после первого диалогового запроса всем, кроме верного ключа, даёт 401 (имитация отказа
//   «из сети без ключа» для проверки ветки отката).
const http = require('http'), fs = require('fs');
const stateFile = process.env.MOCK_STATE, port = Number(process.env.MOCK_PORT || 18080);
const RIGHT = 'Bearer dummy-key-for-imitation-only';
const mode = () => { try { return fs.readFileSync(stateFile, 'utf8').trim(); } catch (e) { return 'ok-nokey'; } };
let served = false, last = null;   // served обнуляется при смене режима (подделка обслуживает все сценарии подряд)
http.createServer((req, res) => {
  let body = '';
  req.on('data', c => { body += c; });
  req.on('end', () => {
    const m = mode(), auth = req.headers['authorization'] || '';
    if (m !== last) { served = false; last = m; }
    const send = (code, obj) => { res.writeHead(code, {'Content-Type': 'application/json'}); res.end(JSON.stringify(obj)); };
    if (m === 'ok-key' && auth !== RIGHT) return send(401, {error: {message: 'unauthorized'}});
    if (m === 'needkey' && auth !== RIGHT) return send(401, {error: {message: 'unauthorized'}});
    if (m === 'needkey-after-first' && served && auth !== RIGHT) return send(401, {error: {message: 'unauthorized'}});
    if (req.url === '/v1/models') return send(200, {object: 'list', data: [{id: 'qwen3.8'}]});
    if (req.url === '/v1/chat/completions') {
      served = true;
      fs.appendFileSync(stateFile + '.requests', JSON.stringify({mode: m, auth: auth ? 'yes' : 'no', body: body}) + '\n');
      const content = m === 'wrong' ? '390' : '391';
      return send(200, {choices: [{message: {role: 'assistant', content: content}, finish_reason: 'stop'}], usage: {prompt_tokens: 20, completion_tokens: 2, total_tokens: 22}});
    }
    send(404, {error: 'not found'});
  });
}).listen(port, '127.0.0.1', () => console.log('mock api on ' + port));
