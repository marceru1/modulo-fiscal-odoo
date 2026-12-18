'use strict';

/**
 * Versões efetivamente instaladas no runner, para a evidência de aceite.
 * O Chromium é o bundle do @playwright/test fixado no package.json; o runtime
 * só precisa rodar `playwright install chromium` na MESMA versão.
 */

const fs = require('node:fs');
const path = require('node:path');

function packageRoot(packageName) {
    try {
        return path.dirname(require.resolve(`${packageName}/package.json`));
    } catch {
        // exports pode bloquear o package.json; sobe a partir do entrypoint.
    }
    let current = path.dirname(require.resolve(packageName));
    while (true) {
        const candidate = path.join(current, 'package.json');
        if (fs.existsSync(candidate)) {
            try {
                const pkg = JSON.parse(fs.readFileSync(candidate, 'utf8'));
                if (pkg.name === packageName) {
                    return current;
                }
            } catch {
                // segue subindo
            }
        }
        const parent = path.dirname(current);
        if (parent === current) {
            return null;
        }
        current = parent;
    }
}

function readJson(file) {
    try {
        return JSON.parse(fs.readFileSync(file, 'utf8'));
    } catch {
        return null;
    }
}

function playwrightVersions() {
    const testRoot = packageRoot('@playwright/test');
    const coreRoot = packageRoot('playwright-core');
    const testPkg = testRoot ? readJson(path.join(testRoot, 'package.json')) : null;
    const browsers = coreRoot ? readJson(path.join(coreRoot, 'browsers.json')) : null;
    const chromium = browsers && Array.isArray(browsers.browsers)
        ? browsers.browsers.find((browser) => browser.name === 'chromium')
        : null;
    return {
        playwright: testPkg ? testPkg.version : null,
        chromiumRevision: chromium ? chromium.revision : null,
        chromiumVersion: chromium ? chromium.browserVersion || null : null,
    };
}

module.exports = { packageRoot, playwrightVersions, readJson };
