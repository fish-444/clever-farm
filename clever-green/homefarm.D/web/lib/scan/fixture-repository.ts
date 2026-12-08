// ShelfScanRepository on the fixture file: state in memory, kept in localStorage so a reload keeps the demo.
import type { ShelfScanFixture } from "./contract";
import {
  applyScan,
  archivePlant,
  canUndo,
  initialState,
  ownerAction,
  resolveMissing,
  restorePlant,
  setPlantPlace,
  undoScan,
  updatePlant,
  type DemoState,
  type ItemAction,
  type MissingAction,
  type PlantPatch,
} from "./logic";
import type { NewGreenhouse, ShelfScanRepository } from "./repository";

const KEY = "clever-green-demo-v2"; // v2: crop is a choice object (D83)

export class FixtureRepository implements ShelfScanRepository {
  readonly mode = "fixture" as const;
  private loading: Promise<void> | null = null;
  private fixture!: ShelfScanFixture;
  private state!: DemoState;
  private listeners = new Set<() => void>();

  constructor(
    private load: () => Promise<ShelfScanFixture>,
    private storage: Storage | null,
    private clock: () => Date = () => new Date(),
  ) {}

  private async ready(): Promise<DemoState> {
    this.loading ??= this.load().then((f) => {
      this.fixture = f;
      this.state = this.read() ?? initialState(f);
    });
    await this.loading;
    return this.state;
  }

  private read(): DemoState | null {
    try {
      const t = this.storage?.getItem(KEY);
      return t ? (JSON.parse(t) as DemoState) : null;
    } catch {
      return null;
    }
  }

  private commit(s: DemoState) {
    this.state = s;
    try {
      this.storage?.setItem(KEY, JSON.stringify(s));
    } catch {
      // storage full or blocked: keep going in memory
    }
    this.listeners.forEach((f) => f());
  }

  private now() {
    return this.clock().toISOString();
  }

  async listGreenhouses() {
    return (await this.ready()).greenhouses;
  }

  async getGreenhouse(id: string) {
    return (await this.ready()).greenhouses.find((g) => g.id === id) ?? null;
  }

  async createGreenhouse(input: NewGreenhouse) {
    const s = structuredClone(await this.ready());
    const id = `gh-${s.greenhouses.length + 1}-${this.clock().getTime()}`;
    s.greenhouses.push({ id, name: input.name, rows: input.rows, slots: input.slots, width_cm: null, depth_cm: null, light: input.light });
    this.commit(s);
    return id;
  }

  async listPlants(greenhouseId: string) {
    const mine = (await this.ready()).plants.filter((p) => p.greenhouse_id === greenhouseId);
    return { active: mine.filter((p) => p.status === "active"), archived: mine.filter((p) => p.status === "archived") };
  }

  async listScans(greenhouseId: string) {
    return (await this.ready()).scans.filter((r) => r.greenhouse_id === greenhouseId).reverse();
  }

  async getScan(scanId: string) {
    return (await this.ready()).scans.find((r) => r.scan_id === scanId) ?? null;
  }

  /** The photo is ignored: the n-th scan of a greenhouse gets the n-th fixture scan (the last one repeats). */
  async startScan(greenhouseId: string, _photo: Blob | null) {
    void _photo;
    const s = await this.ready();
    const done = s.scans.filter((r) => r.greenhouse_id === greenhouseId && !r.undone_at).length;
    const fx = this.fixture.scans[Math.min(done, this.fixture.scans.length - 1)];
    const r = applyScan(s, greenhouseId, { ...fx, taken_at: this.now() }, this.now());
    this.commit(r.state);
    return r.scanId;
  }

  async applyOwnerAction(scanId: string, itemId: string, action: ItemAction) {
    this.commit(ownerAction(await this.ready(), scanId, itemId, action, this.now()));
  }

  async resolveMissing(scanId: string, plantId: string, action: MissingAction) {
    this.commit(resolveMissing(await this.ready(), scanId, plantId, action, this.now()));
  }

  async canUndo(scanId: string) {
    return canUndo(await this.ready(), scanId, this.clock().getTime());
  }

  async undoLatestScan(greenhouseId: string) {
    const s = await this.ready();
    const latest = s.scans.filter((r) => r.greenhouse_id === greenhouseId).at(-1);
    if (!latest) throw new Error("no scan");
    this.commit(undoScan(s, latest.scan_id, this.now()));
  }

  async archivePlant(plantId: string, reason: string) {
    this.commit(archivePlant(await this.ready(), plantId, reason, this.now()));
  }

  async restorePlant(plantId: string) {
    this.commit(restorePlant(await this.ready(), plantId, this.now()));
  }

  async updatePlace(plantId: string, row: number, slot: number) {
    this.commit(setPlantPlace(await this.ready(), plantId, row, slot, this.now()));
  }

  async updatePlant(plantId: string, patch: PlantPatch) {
    this.commit(updatePlant(await this.ready(), plantId, patch, this.now()));
  }

  async listActions() {
    return (await this.ready()).actions;
  }

  subscribe(listener: () => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  /** Dev-only "데모 초기화": back to the fixture's starting state. */
  async reset() {
    await this.ready();
    this.commit(initialState(this.fixture));
  }
}
