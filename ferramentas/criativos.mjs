// Transforma páginas HTML em imagens JPG do tamanho exato dos anúncios.
// O gerar.py chama este arquivo sozinho; não é preciso rodar à mão.
//
// Uso: node ferramentas/criativos.mjs <trabalhos.json>
//   trabalhos.json = { "trabalhos": [ { "url", "largura", "altura", "saida", "maxKB" } ] }
// Para cada trabalho, escreve uma linha JSON na saída padrão:
//   { "saida", "kb", "qualidade", "fraunces", "inter", "quebradas" }  ou  { "saida", "erro" }
//
// Usa o Edge ou o Chrome sem janela. Para escolher outro navegador,
// defina a variável de ambiente NAVEGADOR com o caminho do executável.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';

const env = process.env;
const CANDIDATOS = {
  win32: [
    join(env['PROGRAMFILES(X86)'] || 'C:/Program Files (x86)', 'Microsoft/Edge/Application/msedge.exe'),
    join(env.PROGRAMFILES || 'C:/Program Files', 'Microsoft/Edge/Application/msedge.exe'),
    join(env.PROGRAMFILES || 'C:/Program Files', 'Google/Chrome/Application/chrome.exe'),
    join(env['PROGRAMFILES(X86)'] || 'C:/Program Files (x86)', 'Google/Chrome/Application/chrome.exe'),
    join(env.LOCALAPPDATA || 'C:/', 'Google/Chrome/Application/chrome.exe'),
  ],
  darwin: [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
  ],
  linux: [
    '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium',
    '/usr/bin/chromium-browser', '/usr/bin/microsoft-edge', '/snap/bin/chromium',
  ],
};

const ABAS = 4; // imagens feitas ao mesmo tempo

const dormir = (ms) => new Promise((ok) => setTimeout(ok, ms));
const comLimite = (promessa, ms, msg) => {
  let relogio;
  const limite = new Promise((_, falha) => { relogio = setTimeout(() => falha(new Error(msg)), ms); });
  return Promise.race([promessa, limite]).finally(() => clearTimeout(relogio));
};

function acharNavegador() {
  if (env.NAVEGADOR) return env.NAVEGADOR;
  const achado = (CANDIDATOS[process.platform] || CANDIDATOS.linux).find((c) => existsSync(c));
  if (!achado) {
    throw new Error('não achei o Edge nem o Chrome. Instale um deles ou defina a variável NAVEGADOR.');
  }
  return achado;
}

// O navegador anuncia o endereço de depuração na saída de erro e no arquivo DevToolsActivePort.
function esperarEndereco(proc, perfil) {
  return comLimite(new Promise((ok, falha) => {
    let texto = '';
    proc.stderr.on('data', (pedaco) => {
      texto += pedaco;
      const m = texto.match(/DevTools listening on (ws:\/\/\S+)/);
      if (m) ok(m[1]);
    });
    // Às vezes o Edge se abre de novo em outro processo e este primeiro termina com
    // código 0. Não é erro: o endereço aparece no arquivo do perfil.
    proc.on('exit', (codigo) => {
      if (codigo) falha(new Error(`o navegador fechou sozinho (código ${codigo}).`));
    });
    const arquivo = join(perfil, 'DevToolsActivePort');
    (async () => {
      for (;;) {
        if (existsSync(arquivo)) {
          const [porta, caminho] = readFileSync(arquivo, 'utf8').split(/\r?\n/);
          if (porta && caminho) { ok(`ws://127.0.0.1:${porta}${caminho}`); return; }
        }
        await dormir(150);
      }
    })();
  }), 30000, 'o navegador não respondeu em 30 segundos.');
}

function conectar(endereco) {
  const ws = new WebSocket(endereco);
  let id = 0;
  const pendentes = new Map();
  const ouvintes = new Set();
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pendentes.has(m.id)) {
      const { ok, falha } = pendentes.get(m.id);
      pendentes.delete(m.id);
      if (m.error) falha(new Error(m.error.message || JSON.stringify(m.error))); else ok(m.result);
    } else if (m.method) {
      ouvintes.forEach((f) => f(m));
    }
  };
  const aberto = new Promise((ok, falha) => { ws.onopen = ok; ws.onerror = () => falha(new Error('sem conexão com o navegador.')); });
  const cmd = (method, params = {}, sessionId) => new Promise((ok, falha) => {
    const i = ++id;
    pendentes.set(i, { ok, falha });
    ws.send(JSON.stringify(sessionId ? { id: i, method, params, sessionId } : { id: i, method, params }));
  });
  const evento = (nome, sessionId, limite) => comLimite(new Promise((ok) => {
    const f = (m) => {
      if (m.method === nome && m.sessionId === sessionId) { ouvintes.delete(f); ok(m.params); }
    };
    ouvintes.add(f);
  }), limite, `a página não terminou de abrir (${nome}).`);
  return { ws, aberto, cmd, evento };
}

// Espera as letras e as fotos carregarem e diz o que faltou.
const PRONTO = `(async () => {
  const pedidas = ['700 64px Fraunces', '600 30px Inter', '800 30px Inter'];
  await Promise.race([
    Promise.all(pedidas.map((f) => document.fonts.load(f).catch(() => null))),
    new Promise((ok) => setTimeout(ok, 10000)),
  ]);
  await document.fonts.ready;
  await Promise.all([...document.images].map((img) => img.complete ? null
    : new Promise((ok) => { img.onload = img.onerror = ok; setTimeout(ok, 10000); })));
  await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
  const carregada = (familia) => [...document.fonts].some((f) =>
    f.family.replace(/["']/g, '') === familia && f.status === 'loaded');
  return {
    fraunces: carregada('Fraunces'),
    inter: carregada('Inter'),
    quebradas: [...document.images].filter((img) => !img.naturalWidth).map((img) => img.getAttribute('src')),
  };
})()`;

async function principal() {
  const { trabalhos } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
  if (!trabalhos || !trabalhos.length) return;

  try {
    await desenhar(trabalhos, []);
  } catch (erro) {
    // Alguns servidores do GitHub não deixam o navegador montar a caixa de proteção dele. Lá a máquina é descartada
    // no fim, e as páginas são só as nossas. No seu computador a proteção fica sempre ligada.
    if (!env.GITHUB_ACTIONS || !erro.semNavegador) throw erro;
    await desenhar(trabalhos, ['--no-sandbox']);
  }
}

async function desenhar(trabalhos, extras) {
  const navegador = acharNavegador();
  const perfil = mkdtempSync(join(tmpdir(), 'criativos-'));
  const proc = spawn(navegador, [
    '--headless=new', '--disable-gpu', '--hide-scrollbars', '--mute-audio', '--no-first-run',
    '--no-default-browser-check', '--disable-extensions', '--remote-debugging-port=0',
    `--user-data-dir=${perfil}`, ...extras, 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });

  let conexao;
  try {
    conexao = conectar(await esperarEndereco(proc, perfil).catch((erro) => { throw Object.assign(erro, { semNavegador: true }); }));
    const { aberto, cmd, evento } = conexao;
    await aberto;
    const fila = [...trabalhos];
    const trabalhar = async () => {
      // Cada aba em uma janela própria: numa aba escondida o navegador não desenha a página.
      const { targetId } = await cmd('Target.createTarget', { url: 'about:blank', newWindow: true });
      const { sessionId } = await cmd('Target.attachToTarget', { targetId, flatten: true });
      const pg = (method, params) => cmd(method, params, sessionId);
      await pg('Page.enable');
      await pg('Runtime.enable');
      while (fila.length) await fazer(fila.shift(), pg, sessionId, evento);
    };
    await Promise.all(Array.from({ length: Math.min(ABAS, fila.length) }, trabalhar));
  } finally {
    // Fecha pela conexão: o navegador pode não ser mais o processo que abrimos.
    if (conexao) {
      await comLimite(conexao.cmd('Browser.close'), 5000, '').catch(() => null);
      try { conexao.ws.close(); } catch { /* já fechada */ }
    }
    proc.kill();
    await dormir(400);
    try { rmSync(perfil, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 }); } catch { /* fica na pasta temporária */ }
  }
}

async function fazer(t, pg, sessionId, evento) {
  try {
    await pg('Emulation.setDeviceMetricsOverride', {
      width: t.largura, height: t.altura, deviceScaleFactor: 1, mobile: false,
    });
    const carregou = evento('Page.loadEventFired', sessionId, 30000);
    await pg('Page.navigate', { url: t.url });
    await carregou;
    const r = await comLimite(pg('Runtime.evaluate', {
      expression: PRONTO, awaitPromise: true, returnByValue: true,
    }), 40000, 'a página demorou demais para carregar as letras e as fotos.');
    const info = r.result.value || {};

    let qualidade = 90;
    let dados;
    for (;;) {
      const foto = await pg('Page.captureScreenshot', {
        format: 'jpeg', quality: qualidade,
        clip: { x: 0, y: 0, width: t.largura, height: t.altura, scale: 1 },
      });
      dados = Buffer.from(foto.data, 'base64');
      if (!t.maxKB || dados.length <= t.maxKB * 1024 || qualidade <= 50) break;
      qualidade -= 8;
    }
    mkdirSync(dirname(t.saida), { recursive: true });
    writeFileSync(t.saida, dados);
    console.log(JSON.stringify({ saida: t.saida, kb: Math.round(dados.length / 1024), qualidade, ...info }));
  } catch (erro) {
    console.log(JSON.stringify({ saida: t.saida, erro: erro.message }));
  }
}

principal().catch((erro) => {
  console.error(`Erro: ${erro.message}`);
  process.exit(1);
});
