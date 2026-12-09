// FCFS (First-Come, First-Served) CPU scheduling
// CSC 332 Final Project - Topic 1: CPU Scheduling
// Leo Staro (Group 2)
//
// Reads the process list from input.txt:
//   first line: number of processes
//   each following line: PID  arrival_time  burst_time
// Processes run in arrival order (ties broken by PID), each to completion.
// Prints per-process waiting, turnaround, and response times, the averages,
// and total CPU utilization.

#include <algorithm>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <vector>

using namespace std;

struct Process {
    int pid;
    int arrival;
    int burst;
    int start;
    int completion;
};

int main() {
    ifstream in("input.txt");
    if (!in) {
        cerr << "Could not open input.txt\n";
        return 1;
    }

    int n;
    in >> n;
    vector<Process> procs(n);
    for (int i = 0; i < n; i++) {
        in >> procs[i].pid >> procs[i].arrival >> procs[i].burst;
    }

    // FCFS order: earliest arrival first; if two arrive together,
    // the lower PID goes first.
    vector<Process*> order;
    for (auto& p : procs) order.push_back(&p);
    sort(order.begin(), order.end(), [](const Process* a, const Process* b) {
        if (a->arrival != b->arrival) return a->arrival < b->arrival;
        return a->pid < b->pid;
    });

    int time = 0;
    long totalBurst = 0;
    for (Process* p : order) {
        if (time < p->arrival) time = p->arrival;  // CPU idle until it arrives
        p->start = time;
        time += p->burst;
        p->completion = time;
        totalBurst += p->burst;
    }
    int makespan = time;

    cout << "FCFS Scheduling\n";
    cout << left << setw(6) << "PID" << setw(10) << "Arrival"
         << setw(8) << "Burst" << setw(12) << "Completion"
         << setw(10) << "Waiting" << setw(13) << "Turnaround"
         << "Response\n";

    double sumWait = 0, sumTurn = 0, sumResp = 0;
    for (const auto& p : procs) {
        int waiting = p.completion - p.arrival - p.burst;
        int turnaround = p.completion - p.arrival;
        int response = p.start - p.arrival;
        sumWait += waiting;
        sumTurn += turnaround;
        sumResp += response;
        cout << left << setw(6) << p.pid << setw(10) << p.arrival
             << setw(8) << p.burst << setw(12) << p.completion
             << setw(10) << waiting << setw(13) << turnaround
             << response << "\n";
    }

    cout << fixed << setprecision(2);
    cout << "\nAverage waiting time:    " << sumWait / n << "\n";
    cout << "Average turnaround time: " << sumTurn / n << "\n";
    cout << "Average response time:   " << sumResp / n << "\n";
    cout << "Total CPU utilization:   "
         << 100.0 * totalBurst / makespan << "%\n";
    return 0;
}
