// Compila sala.st com o STruC++ e grava em clp/programa/ o pacote que o OpenPLC Runtime v4 recebe.
// Uso: node clp/gerar.mjs <pasta do STruC++ já compilado>
// Só é necessário se você alterar sala.st.
import { createHash } from 'node:crypto'
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const strucpp = resolve(process.argv[2] ?? '../strucpp')
const { compile } = await import(pathToFileURL(join(strucpp, 'dist/index.js')))
const aqui = dirname(fileURLToPath(import.meta.url))
const fonte = readFileSync(join(aqui, 'sala.st'), 'utf8')
const md5 = createHash('md5').update(fonte).digest('hex')

const r = compile(fonte, { headerFileName: 'generated.hpp', fileName: 'program.st', debug: true, lineMapping: true, md5 })
if (!r.success) {
  console.error(r.errors)
  process.exit(1)
}

const destino = join(aqui, 'programa')
rmSync(destino, { recursive: true, force: true })
mkdirSync(join(destino, 'strucpp_runtime'), { recursive: true })
const gravar = (nome, texto) => writeFileSync(join(destino, nome), texto)

gravar('program.st', fonte)
if (r.cppFiles?.length) r.cppFiles.forEach((f) => gravar(f.name, f.content))
else gravar('generated.cpp', r.cppCode)
gravar('generated.hpp', r.headerCode)
gravar('generated_debug.cpp', r.debugTableCpp)
gravar('debug-map.json', JSON.stringify(r.debugMap, null, 2))
gravar('defines.h', `#pragma once\n#define PROGRAM_MD5 "${md5}"\n`)
gravar('c_blocks.h', '// Sem blocos em C\n')
// Imagem de E/S: 6 palavras em %QW e 1 bit em %QX
const areas = ['bool_input 0 bits', 'bool_output 1 bits', 'byte_input 0 bytes', 'byte_output 0 bytes', 'int_input 0 words',
  'int_output 6 words', 'dint_input 0 dwords', 'dint_output 0 dwords', 'lint_input 0 lwords', 'lint_output 0 lwords',
  'int_memory 0 words', 'dint_memory 0 dwords', 'lint_memory 0 lwords', 'bool_memory 0 bits']
gravar('image.conf', 'format_version=2\n' + areas.map((a) => a.replace(' ', '=')).join('\n') + '\n')
cpSync(join(strucpp, 'src/runtime/include'), join(destino, 'strucpp_runtime/include'), { recursive: true })
cpSync(join(strucpp, 'COPYING.RUNTIME'), join(destino, 'strucpp_runtime/COPYING.RUNTIME'))
console.log('Pacote gravado em', destino)
