import { icons, type LucideIcon } from "lucide-react";

// The first matching row wins, so objects a viewer would recognise come before
// the abstract words that often accompany them.
const symbols: [RegExp, LucideIcon][] = [
  [/\b(cameras?|video|lens|webcams?)\b/i, icons.Video],
  [/\b(routers?|modems?)\b/i, icons.Router],
  [/\b(audio|speech|listen(ing)?|voices?|microphones?)\b/i, icons.AudioLines],
  [/\b(qr|qr[- ]codes?)\b/i, icons.QrCode],
  [/\b(tap|taps|tapped|tapping|contactless|nfc)\b/i, icons.Nfc],
  [/\b(cards?|chip and pin)\b/i, icons.CreditCard],
  [/\b(terminals?|readers?|checkout|tills?)\b/i, icons.Calculator],
  [/\b(banks?|issuers?|acquirers?|bank'?s)\b/i, icons.Landmark],
  [/\b(shops?|stores?|merchants?|retailers?|caf[eé]s?)\b/i, icons.Store],
  [/\b(receipts?|invoices?|bills?)\b/i, icons.Receipt],
  [/\b(money|prices?|pricing|costs?|fees?|payments?|pay|paid|cash|dollars?|pounds?|euros?|budget|cheap(er|est)?)\b/i, icons.Banknote],
  [/\b(charger|chargers|outlets?|sockets?|plugs?|plugged|unplug(ged)?)\b/i, icons.Plug],
  [/\b(charging|charge|charges|recharge|top[- ]?up)\b/i, icons.BatteryCharging],
  [/\b(voltage|volts?|current|amps?|electricity|power|watts?|energy)\b/i, icons.Zap],
  [/\b(runtime|battery life|eighty percent|full charge|full battery|capacity)\b/i, icons.BatteryFull],
  [/\b(batter(y|ies)|cells?|lithium)\b/i, icons.BatteryMedium],
  [/\b(heat|hot|warm|temperatures?|thermal|overheat(ing)?)\b/i, icons.Thermometer],
  [/\b(cold|cool|cooling|frozen|freezing)\b/i, icons.Snowflake],
  [/\b(phones?|mobiles?|smartphones?|iphones?|handsets?)\b/i, icons.Smartphone],
  [/\b(laptops?|computers?|notebooks?)\b/i, icons.Laptop],
  [/\b(tv|tvs|television|streaming|stream)\b/i, icons.Tv],
  [/\b(games?|gaming|consoles?)\b/i, icons.Gamepad2],
  [/\b(headphones?|earbuds?|music|speakers?)\b/i, icons.Headphones],
  [/\b(cars?|vehicles?|driving|drive|parking)\b/i, icons.Car],
  [/\b(wifi|wi-fi|wireless|hotspot)\b/i, icons.Wifi],
  [/\b(bands?|channels?|radio|antennas?|ghz|frequenc(y|ies))\b/i, icons.RadioTower],
  [/\b(signals?|coverage|range|reception)\b/i, icons.Signal],
  [/\b(speeds?|faster|fastest|fast|quick(er)?|bandwidth|performance|throughput)\b/i, icons.Gauge],
  [/\b(slow(s|er|ing|down)?|taper(s|ed|ing)?|drops?|decline[sd]?|falls?|lower|reduced?|less|fewer)\b/i, icons.TrendingDown],
  [/\b(rise[sn]?|rising|higher|increase[sd]?|grows?|growth|more)\b/i, icons.TrendingUp],
  [/\b(scams?|fakes?|fraud|phishing|thie(f|ves)|tamper(ed|ing)?|danger|risks?|warnings?)\b/i, icons.TriangleAlert],
  [/\b(stickers?|labels?|overlays?)\b/i, icons.Sticker],
  [/\b(links?|urls?|domains?|address(es)?|web addresses)\b/i, icons.Link],
  [/\b(screens?|displays?|monitors?)\b/i, icons.Monitor],
  [/\b(browsers?|webpages?|websites?|sites?|pages?|clients?)\b/i, icons.PanelsTopLeft],
  [/\b(scans?|scanned|scanning|scanners?)\b/i, icons.ScanLine],
  [/\b(passwords?|secrets?|auth|access|security|secure|locks?|locked|encrypt(ed|ion)?|pin)\b/i, icons.LockKeyhole],
  [/\b(tokens?|one-time|keys?)\b/i, icons.KeyRound],
  [/\b(approv(e|es|ed|al)|accept(s|ed)?|confirm(s|ed|ation)?|authori[sz](e|ed|ation)|yes)\b/i, icons.CircleCheck],
  [/\b(declin(e|es|ed)|refus(e|es|ed|al)|reject(s|ed)?|block(s|ed)?|denied|stop(s|ped)?|never|avoid)\b/i, icons.Ban],
  [/\b(protect(s|ed|ion)?|safe|safety|safer|privacy)\b/i, icons.ShieldCheck],
  [/\b(homes?|houses?|household|rooms?|walls?|apartments?|flats?)\b/i, icons.House],
  [/\b(offices?|compan(y|ies)|business(es)?|organi[sz]ations?)\b/i, icons.Building2],
  [/\b(cache|disks?|storage|ssds?)\b/i, icons.HardDrive],
  [/\b(servers?|backend)\b/i, icons.Server],
  [/\b(cloud|data ?cent(er|re)s?)\b/i, icons.Cloud],
  [/\b(sql|databases?|postgres|query|queries|ledgers?)\b/i, icons.Database],
  [/\b(git|commits?|branch(es)?|merge|midpoint)\b/i, icons.GitBranch],
  [/\b(files?|documents?|logs?|forms?)\b/i, icons.Files],
  [/\b(api|apis|code|functions?|sdk|scripts?)\b/i, icons.CodeXml],
  [/\b(tests?|testing|verif(y|ies|ied|ication)|checks?|checked)\b/i, icons.ListChecks],
  [/\b(guidance|steps?|instructions?|checklists?)\b/i, icons.ListChecks],
  [/\b(models?|cpus?|gpus?|chips?|processors?|controllers?)\b/i, icons.Cpu],
  [/\b(agents?|bots?|assistants?)\b/i, icons.Bot],
  [/\b(sensors?|measures?|measur(ed|ing)|readings?)\b/i, icons.Activity],
  [/\b(settings?|options?|configur(e|ed|ation)|preferences?|limits?|caps?)\b/i, icons.SlidersHorizontal],
  [/\b(night|overnight|sleep|bedtime)\b/i, icons.Moon],
  [/\b(morning|daytime|sun|outdoors?)\b/i, icons.Sun],
  [/\b(days?|weeks?|months?|years?|dates?|calendar|lifespan|ag(e|es|ing|eing))\b/i, icons.CalendarDays],
  [/\b(time|times|runtime|latency|delays?|timeouts?|seconds?|minutes?|hours?|wait(s|ing)?|later|clock)\b/i, icons.Timer],
  [/\b(net|networks?|nodes?|routing|internet|connections?|links?)\b/i, icons.Network],
  [/\b(devices?|gadgets?|hardware)\b/i, icons.MonitorSmartphone],
  [/\b(messages?|texts?|emails?|inbox|requests?|sends?|sent)\b/i, icons.Send],
  [/\b(maps?|locations?|places?|signs?|posters?|travel|trips?)\b/i, icons.MapPin],
  [/\b(food|meals?|restaurants?|menus?|table)\b/i, icons.Utensils],
  [/\b(bugs?|errors?|failures?|faults?|broken)\b/i, icons.Bug],
  [/\b(repairs?|fix(es|ed)?|tools?|maintenance)\b/i, icons.Wrench],
  [/\b(chemicals?|chemistry|reactions?|lab|stud(y|ies)|research)\b/i, icons.FlaskConical],
  [/\b(constant|steady|same|equal|stable|holds?)\b/i, icons.Equal],
  [/\b(health|wear|stress|strain)\b/i, icons.HeartPulse],
  [/\b(compar(e|es|ed|ison)|trade-?offs?|versus|vs|balance|choices?|choose|decide|decisions?)\b/i, icons.Scale],
  [/\b(look|looks|see|inspect|watch|spot|notice|preview)\b/i, icons.Eye],
  [/\b(search|find|lookup)\b/i, icons.Search],
  [/\b(goals?|targets?|aim)\b/i, icons.Target],
  [/\b(ideas?|tips?|learn|lessons?)\b/i, icons.Lightbulb],
  [/\b(percent|percentage|share|ratio)\b/i, icons.Percent],
  [/\b(repeat(s|ed)?|cycles?|loops?|again|retry|retries)\b/i, icons.RefreshCw],
  [/\b(users?|persons?|people|customers?|buyers?|you|family|families)\b/i, icons.UserRound],
];

const matching = (label: string) => symbols.filter(([pattern]) => pattern.test(label)).map(([, icon]) => icon);
export const narrationSymbol = (label: string): LucideIcon | undefined => matching(label)[0];

// Objects shown side by side must be told apart at a glance. Labels with the
// fewest options choose first. One whose only picture is taken gets none, and
// the scene numbers it instead.
export const distinctSymbols = (labels: string[]): (LucideIcon | undefined)[] => {
  const options = labels.map(matching);
  const result: (LucideIcon | undefined)[] = labels.map(() => undefined);
  labels.map((_, i) => i).sort((a, b) => options[a].length - options[b].length || a - b).forEach(i => {
    result[i] = options[i].find(icon => !result.includes(icon));
  });
  return result;
};
