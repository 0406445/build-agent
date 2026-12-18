import { useEffect, useState } from 'react'
import { FlaskConical, Plus, Trash2, X } from 'lucide-react'
import type { DesignPayload, DesignTest } from '@/api/design'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

export interface UserTestCase {
  scenario: string
  input: string
  expect: {
    tools: string[]
    contains: string[]
    status: string
  }
  source: 'user'
}

interface TestCasesDialogProps {
  open: boolean
  design: DesignPayload | null
  saving: boolean
  error: string | null
  onClose: () => void
  onConfirm: (cases: UserTestCase[]) => void
}

interface Row {
  key: string
  scenario: string
  input: string
  tools: string
  contains: string
  status: string
}

function splitList(value: string): string[] {
  return value
    .split(/[,，\n]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function initialRows(design: DesignPayload | null): Row[] {
  const rows: Row[] = []
  for (const scenario of design?.scenarios ?? []) {
    if (scenario.disposition && scenario.disposition !== 'active' && scenario.disposition !== 'merged') {
      continue
    }
    const tests = scenarioTestsOrEmpty(scenario.tests)
    if (tests.length === 0) {
      rows.push({
        key: `${scenario.name ?? 'scenario'}-proposed`,
        scenario: scenario.name ?? '未命名场景',
        input: '',
        tools: '',
        contains: '',
        status: '',
      })
    } else {
      for (const [index, test] of tests.entries()) {
        rows.push({
          key: `${scenario.name ?? 'scenario'}-${index}`,
          scenario: scenario.name ?? '未命名场景',
          input: test.input ?? '',
          tools: (test.expect?.tools ?? []).join(', '),
          contains: (test.expect?.contains ?? []).join(', '),
          status: test.expect?.status ?? 'success',
        })
      }
    }
  }
  if (rows.length === 0) {
    rows.push({
      key: 'custom-0',
      scenario: '自定义测试',
      input: '',
      tools: '',
      contains: '',
      status: '',
    })
  }
  return rows
}

function scenarioTestsOrEmpty(tests: DesignTest[] | undefined): DesignTest[] {
  return Array.isArray(tests) ? tests : []
}

export function TestCasesDialog({
  open,
  design,
  saving,
  error,
  onClose,
  onConfirm,
}: TestCasesDialogProps) {
  const [rows, setRows] = useState<Row[]>([])

  useEffect(() => {
    if (open) setRows(initialRows(design))
  }, [open, design])

  if (!open) return null

  function updateRow(key: string, patch: Partial<Row>) {
    setRows((current) =>
      current.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    )
  }

  function addRow() {
    if (rows.length >= 10) return
    setRows((current) => (current.length >= 10 ? current : [
      ...current,
      {
        key: `custom-${Date.now()}`,
        scenario: '自定义测试',
        input: '',
        tools: '',
        contains: '',
        status: '',
      },
    ]))
  }

  function removeRow(key: string) {
    setRows((current) => (current.length <= 1 ? current : current.filter((row) => row.key !== key)))
  }

  const filled = rows.filter((row) => row.input.trim())
  const invalid = filled.length === 0

  function submit() {
    if (invalid) return
    const cases: UserTestCase[] = filled.map((row) => ({
      scenario: row.scenario,
      input: row.input.trim(),
      expect: {
        tools: splitList(row.tools),
        contains: splitList(row.contains),
        status: row.status,
      },
      source: 'user',
    }))
    onConfirm(cases)
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      className="flex max-h-[90vh] max-w-2xl flex-col overflow-hidden p-0"
    >
      <DialogHeader className="flex-row items-center justify-between gap-2 space-y-0 border-b border-neutral-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <FlaskConical className="size-4 text-emerald-400" />
          <DialogTitle>测试用例</DialogTitle>
          <DialogDescription className="text-[10px]">
            请填写/确认后再运行
          </DialogDescription>
        </div>
        <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="关闭">
          <X className="size-4" />
        </Button>
      </DialogHeader>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        <p className="text-[11px] leading-5 text-neutral-500">
          用例来自你的需求确认。可以修改输入和期望；没有填期望时，平台只展示实际结果，不判定通过。
        </p>
        {rows.map((row, index) => (
          <div key={row.key} className="rounded-lg border border-neutral-800 bg-neutral-900/40 p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium text-neutral-300">
                {index + 1}. {row.scenario}
              </span>
              <Button
                variant="ghost"
                size="icon-xs"
                className="text-neutral-600 hover:bg-transparent hover:text-red-300"
                onClick={() => removeRow(row.key)}
                title="删除这条用例"
                aria-label="删除这条用例"
              >
                <Trash2 className="size-3.5" />
              </Button>
            </div>
            <Label htmlFor={`case-input-${row.key}`} className="mt-2 block text-[10px] font-normal text-neutral-500">
              输入
            </Label>
            <Textarea
              id={`case-input-${row.key}`}
              value={row.input}
              onChange={(event) => updateRow(row.key, { input: event.target.value })}
              rows={2}
              placeholder="例如：明天下午交周报"
              className="mt-1 min-h-0 resize-y px-2.5 py-2 text-xs"
            />
            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
              <div>
                <Label htmlFor={`case-tools-${row.key}`} className="block text-[10px] font-normal text-neutral-500">
                  期望工具
                </Label>
                <Input
                  id={`case-tools-${row.key}`}
                  value={row.tools}
                  onChange={(event) => updateRow(row.key, { tools: event.target.value })}
                  placeholder="add_todo"
                  className="mt-1 h-8 px-2 py-1.5 text-[11px]"
                />
              </div>
              <div>
                <Label htmlFor={`case-contains-${row.key}`} className="block text-[10px] font-normal text-neutral-500">
                  回复包含
                </Label>
                <Input
                  id={`case-contains-${row.key}`}
                  value={row.contains}
                  onChange={(event) => updateRow(row.key, { contains: event.target.value })}
                  placeholder="周报, 截止"
                  className="mt-1 h-8 px-2 py-1.5 text-[11px]"
                />
              </div>
              <div>
                <Label htmlFor={`case-status-${row.key}`} className="block text-[10px] font-normal text-neutral-500">
                  期望状态
                </Label>
                <Select
                  id={`case-status-${row.key}`}
                  value={row.status}
                  onChange={(event) => updateRow(row.key, { status: event.target.value })}
                  className="mt-1 h-8 px-2 py-1.5 text-[11px]"
                >
                  <option value="">不判定（仅观察）</option>
                  <option value="success">success</option>
                  <option value="error">error</option>
                  <option value="interrupted">interrupted</option>
                </Select>
              </div>
            </div>
          </div>
        ))}

        <Button
          variant="outline"
          size="sm"
          onClick={addRow}
          disabled={rows.length >= 10}
          title={rows.length >= 10 ? '最多 10 条用例' : '添加一条用例'}
        >
          <Plus className="size-3.5" />
          添加一条（{rows.length}/10）
        </Button>
        {error ? <p className="text-[11px] text-red-400">{error}</p> : null}
      </div>

      <DialogFooter className="flex-row items-center justify-between border-t border-neutral-800 px-4 py-3 sm:justify-between">
        <span className="text-[10px] text-neutral-600">
          {invalid ? '至少填写一条用例的输入' : `${filled.length} 条用例`}
        </span>
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            取消
          </Button>
          <Button
            size="sm"
            disabled={invalid || saving}
            onClick={submit}
            className={cn(saving && 'opacity-70')}
          >
            {saving ? '保存并启动…' : '保存并开始验收'}
          </Button>
        </div>
      </DialogFooter>
    </Dialog>
  )
}
