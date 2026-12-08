export const workshopProcesses = [
 ['sheet_cut','钣金下料','sheet'],['sheet_bend','钣金折弯','sheet'],
 ['sheet_hardware','钣金五金','sheet'],['sheet_weld','钣金焊接','sheet'],
 ['sheet_polish','钣金抛光','sheet'],['sheet_coat','钣金喷塑','sheet'],
 ['wood','木工','wood'],['assembly','装配','assembly'],
].map(([code,name,workshopCode])=>({code,name,workshopCode}));
