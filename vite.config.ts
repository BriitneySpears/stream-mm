import {execFileSync} from 'child_process';
import fs from 'fs';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import {defineConfig, type Plugin} from 'vite';

interface PythonPageSpec {
  file: string;
  outDir: string;
  code: string;
}

const PYTHON_PAGES: Record<string, PythonPageSpec> = {
  black: {
    file: 'black_site.py',
    outDir: 'black',
    code: 'import black_site; print(black_site.render_black_site_html(base_url=""), end="")',
  },
  home_alone: {
    file: 'home_alone_site.py',
    outDir: 'home-alone',
    code: 'import home_alone_site; print(home_alone_site.render_home_alone_site_html(base_url=""), end="")',
  },
  new: {
    file: 'new_site.py',
    outDir: 'new',
    code: 'import new_site; print(new_site.render_new_site_html(base_url="", initial_items=[]), end="")',
  },
  lite: {
    file: 'lite_site.py',
    outDir: 'lite',
    code: 'import lite_site; print(lite_site.render_listing_page(base_url="https://ikino.plus", path="/", all_items=[], filtered_items=[], heading="Каталог фильмов и сериалов", page_title="Kino+ — Каталог", description="Фильмы, сериалы и аниме."), end="")',
  },
};

function createPythonPageRenderer() {
  const cache = new Map<string, {mtimeMs: number; html: string}>();
  return (key: keyof typeof PYTHON_PAGES): string | null => {
    const spec = PYTHON_PAGES[key];
    const pyPath = path.resolve(__dirname, spec.file);
    if (!fs.existsSync(pyPath)) return null;
    try {
      const mtimeMs = fs.statSync(pyPath).mtimeMs;
      const hit = cache.get(key);
      if (hit && hit.mtimeMs === mtimeMs) return hit.html;
      const html = execFileSync('python3', ['-c', spec.code], {
        cwd: __dirname,
        encoding: 'utf-8',
        maxBuffer: 8 * 1024 * 1024,
      });
      cache.set(key, {mtimeMs, html});
      return html;
    } catch {
      return null;
    }
  };
}

function serveMiniappPlugin(): Plugin {
  const miniappPath = path.resolve(__dirname, 'miniapp.html');
  const renderPyPage = createPythonPageRenderer();
  return {
    name: 'serve-miniapp-html',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const urlPath = (req.url || '').split('?')[0];
        if (urlPath === '/yandex_ff91ae27e4f7571e.html') {
          const yandexPath = path.resolve(__dirname, 'public', 'yandex_ff91ae27e4f7571e.html');
          if (fs.existsSync(yandexPath)) {
            res.setHeader('Content-Type', 'text/html; charset=utf-8');
            res.setHeader('Cache-Control', 'no-cache');
            res.end(fs.readFileSync(yandexPath, 'utf-8'));
            return;
          }
        }
        if (urlPath === '/miniapp.html' || urlPath === '/app' || urlPath === '/miniapp') {
          if (fs.existsSync(miniappPath)) {
            res.setHeader('Content-Type', 'text/html; charset=utf-8');
            res.setHeader('Cache-Control', 'no-store');
            res.end(fs.readFileSync(miniappPath, 'utf-8'));
            return;
          }
        }
        let pageKey: keyof typeof PYTHON_PAGES | null = null;
        if (urlPath === '/black' || urlPath === '/black/') {
          pageKey = 'black';
        } else if (
          urlPath === '/home-alone' ||
          urlPath === '/home-alone/' ||
          urlPath === '/odindoma' ||
          urlPath === '/odindoma/'
        ) {
          pageKey = 'home_alone';
        } else if (urlPath === '/new' || urlPath === '/new/' || urlPath.startsWith('/new/')) {
          pageKey = 'new';
        } else if (urlPath === '/lite' || urlPath === '/lite/') {
          pageKey = 'lite';
        }
        if (pageKey) {
          const html = renderPyPage(pageKey);
          if (html !== null) {
            res.setHeader('Content-Type', 'text/html; charset=utf-8');
            res.setHeader('Cache-Control', 'no-store');
            res.end(html);
            return;
          }
        }
        if (urlPath.startsWith('/api/')) {
          res.statusCode = 503;
          res.setHeader('Content-Type', 'application/json; charset=utf-8');
          res.end(JSON.stringify({error: 'Backend API (main.py) доступен на основном сервере ikino.plus'}));
          return;
        }
        next();
      });
    },
    closeBundle() {
      const distDir = path.resolve(__dirname, 'dist');
      if (fs.existsSync(miniappPath) && fs.existsSync(distDir)) {
        fs.copyFileSync(miniappPath, path.join(distDir, 'miniapp.html'));
      }
      if (fs.existsSync(distDir)) {
        (Object.keys(PYTHON_PAGES) as Array<keyof typeof PYTHON_PAGES>).forEach((key) => {
          const html = renderPyPage(key);
          if (html !== null) {
            const targetDir = path.join(distDir, PYTHON_PAGES[key].outDir);
            fs.mkdirSync(targetDir, {recursive: true});
            fs.writeFileSync(path.join(targetDir, 'index.html'), html, 'utf-8');
          }
        });
      }
    },
  };
}

export default defineConfig(() => {
  return {
    plugins: [react(), tailwindcss(), serveMiniappPlugin()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, '.'),
      },
    },
    server: {
      // HMR is disabled in AI Studio via DISABLE_HMR env var.
      // Do not modify—file watching is disabled to prevent flickering during agent edits.
      hmr: process.env.DISABLE_HMR !== 'true',
      // Disable file watching when DISABLE_HMR is true to save CPU during agent edits.
      watch: process.env.DISABLE_HMR === 'true' ? null : {},
    },
  };
});
