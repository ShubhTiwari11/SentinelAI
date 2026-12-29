import { readFileSync, readdirSync, writeFileSync } from 'node:fs'

const { packages } = JSON.parse(readFileSync('package-lock.json', 'utf8'))
const notices = []
for (const [path, pkg] of Object.entries(packages)) {
  if (!path || pkg.dev) continue
  const files = readdirSync(path).filter((name) => /^(licen[cs]e|notice)(\.|$)/i.test(name))
  for (const file of files) {
    notices.push(
      `${path.split('node_modules/').pop()} ${pkg.version}\n${readFileSync(`${path}/${file}`, 'utf8')}`,
    )
  }
}
writeFileSync('dist/THIRD_PARTY_NOTICES.txt', notices.join('\n\n'))
