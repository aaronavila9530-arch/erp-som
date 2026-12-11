const fs=require('fs');
require('esbuild').buildSync({entryPoints:['calculator.cjs'],bundle:true,platform:'browser',format:'iife',
  globalName:'SOMDraftCalculator',minify:true,outfile:'../draft-calculator.js',
  banner:{js:'/*!\n'+fs.readFileSync('THIRD PARTY NOTICES.txt','utf8')+'\n*/'}});
