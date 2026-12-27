# Axioms, model, propositions and proofs

This page is copied from the [extended paper](../paper/Lifeline_paper.pdf). Section, table and equation numbers are those of the extended paper, and sections that are not on this page are found there.

The [short paper](../paper/Lifeline_short_paper.pdf) contains four of the propositions under other numbers:

| Subject | Extended paper | Short paper | Checked by |
|---|---|---|---|
| Exact admission over a network | Proposition 1 | – | `tests/test_admission.py` (single cases) |
| Marked and unmarked callers below saturation | Proposition 2 | Proposition 1 | E4, E29 |
| Silence and honesty cannot both be rewarded | Proposition 3 | – | E9 (illustration) |
| Order by the time until help | Proposition 4 | Proposition 4 | E29, `tests/test_help.py` |
| Backlog after an outage | Proposition 5 | Proposition 2 | E4 |
| Users who give up, surges and outages | Proposition 6 | Proposition 3 | E23, E29 |

The checks are programs that anyone can run (see [how to reproduce](../REPRODUCING.md)). A program can find a counterexample, but it does not replace a proof. An expert in queueing theory has not examined the proofs.

## Axioms

### 3.2 The six axioms

**Axiom 1 (Relevance).** *The priority of a request depends on the harm that waiting can cause to the caller or to others who depend on the connection. Characteristics that have no bearing on this harm do not establish priority.*

A connection is valuable to the extent that it prevents harm. The time of arrival, the status of a caller, and the willingness to pay do not by themselves indicate how much harm is at stake. The axiom includes harm to others, because a failed connection of a hospital can harm people who did not call themselves. It thereby covers both grounds that the proposition names, namely urgency and societal importance.

**Axiom 2 (Primacy of life).** *An immediate threat to life takes precedence over every lesser harm, and lesser harms cannot be added up to outweigh it.*

A death cannot be reversed, whereas a lesser harm can often be reduced or compensated later. Moskop and Iserson name human life among the values that triage systems tend to promote [1]. The second half of the axiom is the more demanding one. It excludes the argument that the inconvenience of many callers can justify the delay of one caller whose life is in danger.

The axiom does not rank several threats to life against each other. It would permit a further level if reliable evidence showed that one threat was more severe than another. A few words or a digit do not provide such evidence, and a ranking that is not supported by evidence would contradict Axiom 6. Lifeline therefore treats all recognised threats to life as equally severe, so that Axiom 3 decides between them. This treatment is a design choice that follows from the available evidence and not from Axiom 2.

**Axiom 3 (Equal claims).** *Callers whose need is equally severe have an equal claim to timely help. Among them, the caller who would otherwise wait longest for help takes precedence.*

This axiom is a proposed distributive principle for deciding between claims that are otherwise equal. It is not a scientifically established rule for saving the most lives, and Section 6.11.5 shows that it can even reduce the expected number of survivors. A caller in danger needs help and not merely a connection. The time that counts therefore ends when help can arrive, and it includes the way that help has to travel. If two needs are equally severe, this time is the only difference between them that Axiom 1 allows to count, and an equal claim means that these times should be as equal as possible. The axiom does not demand that help reaches as many callers as possible within a certain time. Such an aim would favour callers who are close to help and would impose the longest times on those who are far away. It is a defensible aim, and an authority that prefers it would have to reject Axiom 3. The axiom does not consider how likely it is that help will succeed. Medical triage can take the expected benefit into account, because a trained person examines the patient. A network does not have a comparable basis for such a judgement.

**Axiom 4 (Precaution).** *Missing information about a danger is not evidence that there is no danger. A request whose urgency is unknown is therefore not placed behind a request that is known to be able to wait.*

A caller may not answer because the danger itself prevents an answer. The two possible errors also differ in their severity, since a delay of a caller in danger can cost a life, whereas the early connection of a harmless request costs other callers time. The axiom does not require that a request of unknown urgency precedes a described injury, because it compares this request only with requests that are known to be able to wait.

**Axiom 5 (Constancy).** *The claim of one request relative to another does not depend on the capacity of the network. A loss of capacity can reduce the information about requests and delay their connection, but it does not change the principles by which they are compared.*

The need of a caller arises from the situation of this caller and not from the condition of a station. The axiom is the reason for the second sentence of the proposition, which demands that the order is maintained however little of the network is left.

**Axiom 6 (Accountability).** *The access to a scarce connection is decided by rules that are fixed in advance, and the reason for every decision is open to inspection.*

Callers who have to wait bear the consequences of a decision that they did not make. Daniels and Sabin argue for limits in health care that the reasons for such decisions have to be public and relevant [2], and the same demand applies to a network that decides whose call is delayed.

### 3.3 Derivation of the form of the order

The axioms do not determine every detail of an order, but they determine its form in five steps.

1. *Evidence before the connection.* Axiom 1 requires evidence about the harm that is at stake. The order is decided before a call is connected, so the evidence has to be obtained before the connection as well. The first of the three tasks in Section 1.3 follows from this step.

2. *Levels instead of a score.* Axiom 2 excludes a weighted score in which several small advantages could outweigh a threat to life. The order therefore consists of levels that are compared one after another, and at least threats to life have to form a level of their own.

3. *Order within a level.* Suppose that caller $`i`$ calls at the time $`a_i`$ and that help needs the time $`\delta_i`$ to arrive. If this caller is connected at the time $`t`$, help can arrive $`t - a_i + \delta_i`$ after the call at the earliest. At any time $`t`$, this value is largest for the caller with the smallest $`a_i - \delta_i`$. Axiom 3 therefore places this caller first, and Proposition 4 in Section 6.11.5 shows that the rule makes the times until help can arrive as equal as possible. If the travel times are equal, the rule is the order of arrival. FCFS thus remains valid between equal claims, but it is not valid between unequal ones.

4. *A place for the unknown.* Axiom 4 requires a separate place for requests of unknown urgency, above those that are known to be able to wait.

5. *One set of rules.* Axioms 5 and 6 require that the same fixed rules apply in every state of the network. A language model may provide evidence about a request, but it may not determine the order, because the reasons for its output cannot be inspected in the same way as a rule.

### 3.5 Necessity and consistency

A set of axioms should not contain a statement that follows from the others. Table 5 therefore names, for each axiom, an order that violates this axiom and satisfies the other five. Each axiom consequently excludes something that the others would allow.

**Table 5.** For each axiom, an order that violates only this axiom.

| Violated axiom | Order that satisfies the other five axioms |
|---|---|
| 1. Relevance | Threats to life and requests of unknown urgency are placed first, and all remaining requests form one group in which only the time until help can arrive counts. An injured caller then does not precede a caller whose request can wait. |
| 2. Primacy of life | Every harm receives a number of points, and a sufficient number of lesser harms outweighs a threat to life. |
| 3. Equal claims | The levels are respected, but lots decide between callers whose need is equally severe. |
| 4. Precaution | Callers who have not answered are placed behind callers whose request is known to be able to wait. |
| 5. Constancy | Hospital lines precede injured callers while the station is congested, and injured callers precede hospital lines as soon as the station has failed. |
| 6. Accountability | The order is the same as in Lifeline, but it is produced by a model that does not state its reasons. |

The axioms should also not contradict each other. The rules of the gateway in Section 6.2 show that they can be fulfilled together. An automated test places calls with all 4,040 combinations of the signals that these rules distinguish, and none of the resulting places contradicts Axioms 1, 2, 4, or 6, with the definition of a request that is known to be able to wait from Section 3.4. Axioms 3 and 5 were tested with examples.

Two axioms have a price. Axiom 4 gives an advantage to callers who do not answer although their request could wait, and Proposition 3 in Section 6.11.4 shows that no order can avoid this advantage without a further sign of distress. Axiom 2 allows that callers with lesser needs wait very long if threats to life use the whole capacity, which Section 10.7 discusses.

## Model

### 4.1 System model

A *station* is a part of the access network that can carry a limited number of simultaneous calls, for example a cell or a group of cells that share a transport link. Station $`m`$ has $`c_m(t)`$ channels at time $`t`$. The number can change during an emergency, and it is zero if the station is down. Callers issue call requests. Request $`i`$ is described by the tuple

```math
r_i = (a_i, m_i, u_i, \tau_i, \theta_i, x_i) \qquad (1)
```

where $`a_i`$ is the arrival time, $`m_i`$ the serving station, $`u_i`$ the caller, $`\tau_i`$ the duration of the call if it is connected, $`\theta_i`$ the time for which the caller is willing to wait, and $`x_i`$ the true situation of the caller. The system does not observe $`x_i`$, $`\tau_i`$, or $`\theta_i`$. It observes the arrival, the station, the identity asserted by the network, the dialled number, and whatever the caller says while waiting.

Let $`Y_i(t)`$ denote the information that is available about request $`i`$ at time $`t`$. It contains an option chosen from a short list, free text, and the time at which each arrived, and it may be empty. An *interpretation function* $`\phi`$ maps this information to a small set of attributes, and an *ordering rule* $`\pi`$ maps the attributes to a key:

```math
k_i(t) = \pi(\phi(Y_i(t)), z_i, a_i) \qquad (2)
```

where $`z_i`$ contains facts that do not depend on the interpretation, namely whether the line is registered as a hospital, care home, or rescue organisation, whether an emergency number was dialled, and how long help would need to reach the caller. The keys are totally ordered. When a channel of station $`m`$ is free at time $`t`$ and $`Q_m(t)`$ is the set of requests that wait for it, the system connects

```math
i^*(t) = \text{arg min}_{i \in Q_m(t)} k_i(t) \qquad (3)
```

Once connected, a call keeps its channel until it ends. The rule is therefore non-preemptive. FCFS is the special case $`k_i = a_i`$, and identity-based priority is the special case in which $`k_i`$ depends only on $`z_i`$ and $`a_i`$.

The simulator generalises the station to a network. A *session* of any kind, for instance a voice call, a text message, a data link, or a radio transmission, needs $`d_i`$ units of capacity from a zone, and the usable capacity depends on towers, transport links, and satellite terminals that several zones may share. Section 6.8 defines admission for this case.

Table 7 lists the symbols that are used repeatedly.

**Table 7.** Notation.

| Symbol | Meaning |
|---|---|
| $`c`$, $`\mu`$ | Number of channels of a station; rate at which one call ends (the inverse of the mean duration) |
| $`\lambda_k`$, $`\rho_k`$ | Arrival rate of class $`k`$; load of class $`k`$, equal to $`\lambda_k / (c \mu)`$ |
| $`\rho`$ | Total offered load of a station; values above 1 describe overload |
| $`\sigma_k`$ | Cumulative load of classes 1 to $`k`$ |
| $`W_k`$, $`W_0`$, $`W_F`$ | Mean wait of class $`k`$; mean time until the next channel is released, weighted by the probability that all are busy; mean wait under FCFS |
| $`p`$, $`s`$, $`f`$, $`q`$ | Share of urgent callers; sensitivity; false-alarm rate; share of callers classified as urgent |
| $`R_u`$, $`R_o`$ | Mean wait of urgent callers and of other callers, each divided by $`W_F`$ |
| $`d_i`$, $`C`$ | Capacity units needed by session $`i`$; capacity of a cell in units |
| $`\theta`$ | Time for which a caller is willing to wait |
| $`k_i`$, $`\ell_i`$, $`a_i`$ | Key of request $`i`$; its level; start of the place in the line |
| $`\delta_i`$ | Head start of request $`i`$, equal to the travel time between the caller and help |

### 4.2 Assumptions

The formulation rests on five assumptions, which later sections test or discuss.

1. *Signalling survives.* A call request, or at least a text message, reaches the gateway, although a voice channel is not available. This holds when the shortage lies in traffic channels, in the transport or core network, or at the destination. It does not hold when the telephone does not have radio contact with any station.

2. *Callers can answer.* Some callers can read a message and send a short answer while their call waits. The share of such callers is a parameter of the evaluation.

3. *Channels are countable.* The operator can state how many calls a station can carry, and the gateway sees every call that occupies one of these channels. Otherwise the gateway would connect too many or too few calls.

4. *Calls in progress are protected.* A call that has been connected is not interrupted in favour of a more urgent one. This is a design choice and does not follow from the axioms. The reason is that the system cannot know which conversation is saving a life at that moment, and an erroneous interruption would be more harmful than a short additional wait.

5. *Registered lines are used for their function.* According to Axiom 1, the status or subscription of a caller does not make a request urgent. A registered line of a hospital, a care home, or a rescue organisation receives priority nevertheless, because it is assumed that other people depend on this line during an emergency.

### 4.3 Objective

Suppose that delaying request $`i`$ by $`w_i`$ causes harm $`h(x_i) w_i`$, where the harm rate $`h`$ depends on the situation. The system should minimise the expected harm

```math
H = E \sum_i h(x_i) w_i \qquad (4)
```

A numerical solution of this problem would require values for $`h`$, and such values would imply a rate of exchange between, for example, one minute for a person who is not breathing and a number of minutes for people with everyday calls. This paper avoids that step and assumes only an ordinal statement: there are levels of urgency, and the harm rate of a higher level exceeds that of a lower level by so much that the system should not trade one against the other. For threats to life, this statement is Axiom 2, and its extension to the lower levels is a design choice. Under this assumption the objective becomes lexicographic. The wait of the highest level is reduced first, the wait of the second level is reduced subject to the first, and so on. The restriction to an ordinal statement has a practical advantage as well, because every decision can be explained by naming the first rule that separated two callers, as Axiom 6 demands.

The objective does not determine the order within a level. If the requests of a level have the same harm rate and are all connected eventually, and if the times at which channels are released do not depend on the order, the sum of their waiting times is the same for every order (Proposition 4), and so is their expected harm. Axiom 3 fills this gap, because it selects the order in which the longest time until help can arrive is as short as possible. If harm does not grow in proportion to time, however, the order within a level does change the expected harm, and the order that Axiom 3 selects can then differ from the one that minimises it. Section 6.11.5 describes this conflict. In this case, Axiom 3 takes precedence in this paper.

Lexicographic priority has a known disadvantage. When the higher levels alone exceed the capacity, lower levels receive nothing. The analysis in Section 6.11 determines when this happens, and Section 10.7 discusses whether it is acceptable.

## Statements about the order of calls

### 6.11.1 Waiting times and conservation

Let class 1 be the most urgent of $`K`$ classes, let $`\rho_k = \lambda_k / (c \mu)`$, and let $`\rho`$ be the sum of the class loads, with $`\rho < 1`$. For non-preemptive priority, the mean wait of class $`k`$ is [3], [4]

```math
W_k = \frac{W_0}{(1 - \sigma_{k-1})(1 - \sigma_k)}, \quad \sigma_k = \sum_{j=1}^{k} \rho_j \qquad (9)
```

with $`\sigma_0 = 0`$ and $`W_0 = P_w / (c \mu)`$, where $`P_w`$ is the Erlang C probability that an arriving request finds all channels in use [5]. Under FCFS, every class waits

```math
W_F = \frac{W_0}{1 - \rho} \qquad (10)
```

The conservation law [6] takes a simple form when mean durations are equal:

```math
\sum_{k=1}^{K} \frac{\lambda_k}{\lambda} W_k = W_F \qquad (11)
```

Equation (11) expresses requirement R1 in quantitative terms. The average wait over all callers is the same under Lifeline and under FCFS. Every second that a caller in danger gains is paid for by other callers, although the loss is spread over a larger group. If urgent callers make up 10% of the calls, one minute gained per urgent caller costs each other caller less than 7 seconds on average.

### 6.11.2 Imperfect classification

Suppose that a share $`p`$ of the callers is urgent. The classifier marks an urgent caller as urgent with probability $`s`$, its *sensitivity*, and a non-urgent caller as urgent with probability $`f`$, its *false-alarm rate*. The share that is marked as urgent is

```math
q = p s + (1 - p) f \qquad (12)
```

Marked callers have priority over unmarked callers. Applying Equation (9) to the marked and unmarked groups and averaging over the outcomes of the classifier gives the ratio of the mean wait of urgent callers to the FCFS wait:

```math
R_u = \frac{1 - \rho s}{1 - \rho q}, \quad R_o = \frac{1 - \rho f}{1 - \rho q} \qquad (13)
```

where $`R_o`$ is the corresponding ratio for callers who are not urgent.

**Proposition 2.** *In the model above with* $`0 < p < 1`$ *and* $`0 < \rho < 1`$*, prioritisation shortens the mean wait of urgent callers compared with FCFS if and only if* $`s > f`$*. The condition does not depend on the load, on the share of urgent callers, or on the number of channels.*

The derivation is in Appendix A. The proposition has a direct interpretation. The quantity $`s - f`$ is Youden’s index, a standard measure of a diagnostic test, and every classifier with an index above zero helps the people for whom it is intended. The requirement for a benefit is thus modest. The *size* of the benefit, however, depends strongly on the load. For $`p = 0.1`$, $`s = 0.9`$, and $`f = 0.05`$, urgent callers wait 68% of the FCFS time at $`\rho = 0.4`$ and 22% at $`\rho = 0.9`$. Prioritisation is most effective when the network is close to saturation, which is the situation for which it is intended.

The partial derivatives of $`R_u`$ describe the relative importance of the two errors:

```math
\frac{\partial R_u}{\partial s} = -\frac{\rho (1 - p)(1 - \rho f)}{(1 - \rho q)^2}, \quad \frac{\partial R_u}{\partial f} = \frac{\rho (1 - p)(1 - \rho s)}{(1 - \rho q)^2} \qquad (14)
```

Their ratio gives the number of percentage points of additional false alarms that cancel one percentage point of additional sensitivity:

```math
E_x = \frac{1 - \rho f}{1 - \rho s} \qquad (15)
```

**Corollary 1.** *For* $`s > f`$*, the exchange rate* $`E_x`$ *is greater than 1 and increases with the load.*

At $`\rho = 0.9`$, $`s = 0.9`$, and $`f = 0.05`$, the exchange rate is 5.0. One percentage point of sensitivity is therefore worth five percentage points of false alarms, even if only the mean wait of urgent callers is considered. This result supports the third principle in Section 6.1: rules that move doubtful cases upwards accept more false alarms in exchange for fewer missed emergencies, and near saturation this exchange is favourable over a wide range. It also gives the limit of the principle, since the advantage ends when the additional false alarms exceed the exchange rate. The empirical relation between overtriage and mortality [7] is a reminder that this limit exists in practice.

**Corollary 2.** *If each unit of waiting costs* $`C_u`$ *for urgent callers and* $`C_o`$ *for other callers, prioritisation changes the expected cost per caller by* $`p (C_u - C_o)(R_u - 1) W_F`$*, which is negative if and only if* $`s > f`$ *and* $`C_u > C_o`$*, or* $`s < f`$ *and* $`C_u < C_o`$*.*

Prioritisation is therefore justified, in terms of total cost, by nothing more than the statement that a minute is worth more to a person in danger than to other callers, together with a classifier that is better than chance.

### 6.11.3 Overload and saturation

During an emergency the load often exceeds 1. The waiting line then grows until callers give up, and Equation (9) no longer applies to the lowest class. A class that has priority remains protected as long as the load of its own class and of all higher classes stays below the capacity:

```math
\sigma_k < 1 \qquad (16)
```

Let $`q_4`$ be the share of requests that are placed at levels 1 to 4 of the gateway. If the offered load is $`\rho`$, the callers of these levels wait briefly as long as $`\rho q_4 < 1`$, and the shortage falls on level 5. When $`\rho q_4`$ approaches 1, the upper levels begin to compete with one another, and the first to lose are the callers of level 4, most of whom have not answered.

The value of $`q_4`$ depends on participation. If a share $`g`$ of the callers is everyday callers and a share $`b`$ of them answers and is read correctly, then $`q_4 \approx 1 - g b`$. With $`g = 0.83`$ and with 60% of callers answering, of whom a few are misread or claim a danger that does not exist, $`q_4`$ is about 0.52, so protection of level 4 should end at a load of about 1.9 at the latest. It ends earlier in practice, because everyday callers are at level 4 until their answer has been received, and some of them are connected during this time. This prediction is compared with the simulation in Section 9.3.3.

The analysis yields a design rule that is not obvious at first. The protection of people in danger who *cannot* answer depends on whether people with everyday calls *do* answer. Information from callers without a need is therefore valuable to callers with a need, and the next subsection shows that this creates an incentive problem that no order can remove.

### 6.11.4 Silence and honesty

Everyday callers can choose whether to answer. Suppose that silent callers do not give any other sign of their situation, so that the gateway treats all of them alike, and that silent callers in danger and silent everyday callers do not differ in the times of their calls or in their patience. Let $`W_S`$ be the mean wait of silent callers and $`W_H`$ the mean wait of everyday callers who answer honestly.

**Proposition 3.** *Under these conditions, an order cannot have both of the following properties: (a) silent callers in danger wait for a shorter time than everyday callers who answer honestly, and (b) an everyday caller does not gain waiting time by remaining silent.*

The proof is short. Since the order cannot separate silent callers from one another, silent callers in danger wait $`W_S`$ on average, and so do silent everyday callers. Property (a) therefore requires $`W_S < W_H`$, whereas property (b) requires $`W_S \ge W_H`$. The proposition does not depend on the number of levels, on the queueing discipline, or on the load. The reward for silence that Section 9.3.3 measures is consequently not an error of a particular rule. It is the price of Axiom 4, which protects people who cannot answer.

The assumptions of the proposition also show where a solution can be sought. The first possibility is an additional sign that silent people in danger give and other silent callers do not, for example repeated attempts to call. Such a sign loses its value when everyday callers learn to imitate it. The second possibility is a benefit for honest callers that does not consist of a shorter wait, for example the freedom to put the telephone away. The third is to accept a compromise between the two properties. Section 9.4.1 measures such compromises.

### 6.11.5 Order within a level

The preceding results concern the order between groups of callers. The head start in Equation (5) determines the order within a group of callers who have the same level and the same value of $`e_i`$. Let $`t_i`$ be the time at which request $`i`$ of such a group is connected. Help reaches the caller after the travel time $`\delta_i`$, so the time from the call to the arrival of help is at least

```math
L_i = t_i - a_i + \delta_i \qquad (17)
```

**Proposition 4.** *Consider the requests of one group at a station, and suppose that all of them are eventually connected and that the instants at which the group receives a channel do not depend on which of its requests is chosen. Then the choice of the waiting request with the smallest* $`a_i - \delta_i`$ *at every such instant minimises* $`\sum_i f(L_i)`$ *for every convex function* $`f`$*. In particular, it minimises the largest* $`L_i`$ *of the group and the variance of the* $`L_i`$*. The sum of the waiting times is the same for every order.*

The proof is in Appendix A. The proposition states that the times until help are distributed as equally as the arrivals and the released channels permit, which is the purpose of Axiom 3. Marshall, Olkin, and Arnold describe this comparison of distributions as majorisation [8]. The proof uses the exchange argument that is known from the scheduling of jobs with due dates, where serving the earliest due date first minimises the maximum lateness [9]. In queueing theory, a priority that combines the time of arrival with a constant for each customer has been studied since the work of Jackson [10]. The proposition does not require knowledge of future calls. Its main assumption is that the duration of a call does not depend on the distance of the caller, and callers who give up are outside its scope. Travel times above the limit of 60 minutes enter with the value of the limit.

**Corollary 3.** *Within a group, a request* $`j`$ *can precede an earlier request* $`i`$ *only if* $`a_j - a_i < \delta_j - \delta_i`$*, and hence only if it arrived less than 60 minutes later.*

The corollary follows directly from the comparison of the keys. It distinguishes the head start from the simpler rule that always connects the most distant caller first. Under the simpler rule, a caller next to a hospital can be overtaken without limit as long as distant callers continue to arrive. Under the head start, every caller is overtaken by a limited group of later callers and moves forward with time.

Both statements have a sober side. The order within a group does not create additional capacity, so the mean wait remains the same, and every minute that a distant caller gains is lost by a caller who is closer to help. What improves is the situation of the person whom help reaches last. The rule does not maximise the number of callers whom help reaches within a certain time, which a rule in favour of nearby callers could increase. Whether this exchange is desirable is a question of values, which Section 10.7 takes up.

The proposition even shows that the rule can reduce the number of survivors. Suppose that the chance of survival falls exponentially with the time until help, so that it equals $`e^{-L_i / \sigma}`$ with a time constant $`\sigma`$. This function is convex, so the rule minimises the sum of the chances over the group, and every other order leads to at least as many expected survivors. The reason is that a minute is worth most to a caller whom help can reach soon. If the chance of survival falls slowly at first and quickly later, the function is concave in the first part, and the opposite can be true. The rule therefore expresses the value judgement of Axiom 3 and not a medical optimum. Section 9.8 reports the size of the effect.

### 6.11.6 Overload and the backlog after an outage

Proposition 2 assumes a load below 1. The situations for which Lifeline is intended violate this assumption, since the demand exceeds the capacity or the capacity is zero. The following result does not need it. It considers a group of requests that wait together, for example when a failed station returns, and it treats all levels at once. A described danger counts as a separate level above a danger that was indicated only by an option, so that the requests of one level differ only in their time and in the travel time of help.

**Proposition 5.** *Suppose that a group of requests waits, that nobody gives up, that the instants at which channels become available do not depend on the order, and that the situation of a caller is independent of the position in the order of arrival and of the order within a level. Let* $`S_k`$ *be the share of callers in danger who are placed at level* $`k`$ *or a higher one, let* $`Q_k`$ *be the corresponding share of all callers, and let* $`B_1 \le B_2 \le \dots \le B_K`$ *be the mean connection times of the levels. Callers in danger are then connected earlier than under FCFS by*

```math
G = \sum_{k=1}^{K-1} (S_k - Q_k)(B_{k+1} - B_k) \qquad (18)
```

*on average. This value cannot be negative if* $`S_k \ge Q_k`$ *for every level.*

The proof is in Appendix A. With only two levels, $`S_1`$ is the sensitivity $`s`$ and $`Q_1`$ is the marked share $`q`$, and the gain is $`(s - q)(B_2 - B_1)`$. It is positive exactly when $`s > f`$, so the condition of Proposition 2 remains valid for a backlog of any size, for every distribution of call durations, and for every pace at which a station recovers.

The proposition also describes when harm is possible. The condition $`S_k \ge Q_k`$ fails if other callers reach some level more often than callers in danger do. This would happen, for example, if more than half of all callers claimed a danger while less than half of the callers in danger answered. It also fails if callers in danger hardly ever answer while injured callers do, because silent callers are placed at level 4. The simulation without any answers shows the small harm that remains in this case, since registered lines are then the only calls with priority.

In a lasting overload, a similar statement holds for the callers at the top. All channels are then in use, so that a channel becomes free every $`1/(c \mu)`$ on average, and Equation (9) with $`P_w = 1`$ gives a mean wait of

```math
W_1 = \frac{1}{c \mu (1 - \rho q)} \qquad (19)
```

for marked callers as long as $`\rho q < 1`$, whereas the wait under FCFS grows without a limit. With 60 channels, a mean duration of 180 seconds, a load of 3, and a marked share of 25%, this value is 12 seconds. The restriction $`\rho q < 1`$ is the same as in Equation (16). The order protects the callers at the top only while they do not fill the station by themselves.

### 6.11.7 Callers who give up

Propositions 2 and 5 assume that nobody gives up. During an overload, however, callers who give up are what keeps the line finite. The following result includes them. It allows any arrivals, any number of channels over time, and any distribution of the call durations, so that it covers a steady load, a surge, a complete outage, and a partial return with one statement. In return, it requires that callers give up after exponentially distributed times, because the time that a caller has already waited must not contain information about the time that the caller will still wait.

**Proposition 6.** *Suppose that the arrivals at a station and the number of its channels follow any course over time, also with zero channels, that does not depend on the order. Call durations are independent and have the same distribution for all callers, and callers give up after independent exponential times with mean* $`\tau`$*. The level of a caller is known at the time of the call. This level, and whether the caller is in danger, are independent of the time of the call, the other arrivals, the durations, the patience, and other callers. The order within a level is independent of whether a caller is in danger. Let* $`W_k`$ *be the mean wait at level* $`k`$ *until the caller is connected or gives up. Then the following statements hold.*

1. *For every order that does not leave a channel free while a call waits and that does not use the duration or the patience of a call, the mean wait of all callers and the share of all callers who give up are the same as under FCFS.*

2. *With the order by level,* $`W_1 \le W_2 \le \dots \le W_K`$*.*

3. *With this order, callers in danger wait less than under FCFS by*

```math
G = \sum_{k=1}^{K-1} (S_k - Q_k)(W_{k+1} - W_k) \qquad (20)
```

*and the share of them who give up decreases by* $`G / \tau`$*. Both values cannot be negative if* $`S_k \ge Q_k`$ *for every level.*

The proof is in Appendix A. The first statement extends the conservation law of Equation (11) to overload and outages: an order cannot reduce the number of callers who give up, and it only decides who they are. The third statement gives the tolerance of the system towards misuse. If a claim of danger becomes as frequent among everyday callers as a recognised danger is among callers in danger, then $`S_k = Q_k`$, and the order is as good as FCFS and not worse. No other rule that uses only these claims could do better, because the claims no longer contain information. If false claims become even more frequent, the order does harm.

The proposition does not require Poisson arrivals or exponential durations. Its remaining assumptions are the exponential patience, the equal distribution of the durations, the patience, and the times of arrival for callers in danger and other callers, and an order within a level that is independent of danger. The condition on the times of arrival is easily violated in a surge. Callers at its beginning wait only briefly under FCFS, so if callers in danger call early and are not recognised, an order can delay them although $`S_k \ge Q_k`$ holds. The condition on the order within a level can be violated because Lifeline uses the travel time of help. If callers in danger are closer to help than others whom the gateway has placed at the same level, for example because of false claims, they wait longer than the formula states. The comparison of two callers in danger is not affected, and Axiom 3 intends that the more distant one is connected first. If the station loses channels, calls that are interrupted by this loss must not be chosen by their level. Sections 9.11.1, 9.11.3, and 9.11.4 examine what happens if they are not fulfilled. The assumption that the level is known at the time of the call is not fulfilled exactly either, since an answer takes some time.

## Statement about the simulator

### 6.8 Admission over a capacity network

In a damaged network the channels of a zone are not a single number. Towers cover several zones, and several towers share a transport link. Connecting a session in one zone can remove capacity from another, and traffic can sometimes be moved from one tower to another in order to make room. The simulator models this situation as a flow network. Figure 7 shows an excerpt.

*Figure 7 (in the extended paper). Excerpt of the capacity network for the dense urban scenario. A session is feasible if its demand can be routed from the source to its zone in addition to the sessions that were admitted before it.*

A source feeds the core network, which feeds transport links, which feed towers and satellite terminals, which feed the zones that they cover. Every asset is split into an input node and an output node joined by an edge whose capacity equals that of the asset. A transport link therefore limits all towers behind it. TETRA sites and mesh nodes form separate branches. A session $`i`$ in zone $`z`$ is a terminal node that is connected to $`z`$ by an edge of capacity $`d_i`$. Capacities are stored as integers in units of one hundredth of a voice call, so that results do not depend on rounding.

Let $`\nu(A)`$ be the value of a maximum flow to the terminals of a set $`A`$ of sessions. The set is *routable* if all of its demands can be satisfied at once:

```math
\nu(A) = \sum_{i \in A} d_i \qquad (7)
```

Sessions are considered in the order of their keys. Session $`i`$ is admitted if the set of the sessions admitted so far together with $`i`$ is routable. Algorithm 2 gives the procedure, which uses shortest augmenting paths [11], [12]. An augmenting path may redirect the flow of an admitted session to another tower, but it cannot reduce that flow, because the edge of an admitted terminal is saturated and is not part of any path to another terminal.

**Algorithm 2. Lexicographic admission in one simulated minute**

> **input:** capacity network *G*, sessions in progress *P*, ordered waiting sessions *i*₁, *i*₂, …, *i*ₙ<br>
> end the sessions of *P* whose duration has elapsed<br>
> route the remaining sessions of *P*; a session that cannot be routed is dropped and waits again<br>
> route the background traffic that is already connected<br>
> **for** each waiting session *i* in order **do**<br>
>   search augmenting paths from the source to the terminal of *i*, up to the demand *d*<br>
>   **if** the full demand was routed **then** admit *i*<br>
>   **else**<br>
> &emsp;&emsp;undo the partial flow of *i*<br>
> &emsp;&emsp;**if** *i* is in tier T1 or T2 **and** its zone could ever carry *i* **then** reserve the capacity that *i* could use now<br>

For a vector of admission decisions $`(y_1, \ldots, y_n)`$ with $`y_i = 1`$ if session $`i`$ is admitted, the following statement holds.

**Proposition 1.** *For a fixed network and a fixed order, and without reservations, Algorithm 2 produces the lexicographically largest vector* $`(y_1, \ldots, y_n)`$ *among all routable sets of sessions.*

The proof is in Appendix A. The proposition states precisely in which sense the order is respected: a session can be refused only if it does not fit next to the more urgent sessions that were admitted. It does not claim that the number of sessions, or their total value, is maximal. Maximising a total value contains the knapsack problem and would allow several small sessions to displace a large urgent one, which the lexicographic objective in Section 4.3 excludes.

Sessions compete with *background traffic*, which represents the everyday communication of the population. It is modelled as a divisible quantity. A share of $`1 - \exp(-\Delta / h)`$ of the connected background traffic ends in each interval of length $`\Delta`$, with a mean duration $`h`$ of 3 minutes, and new demand arrives at a matching rate. Background demand that has waited for more than 5 minutes gives up. Sessions of tiers T1 to T3 are considered before the waiting background traffic, whereas routine and non-urgent sessions are considered together with it in order of arrival.

#### 6.8.1 Reservation for large sessions

A strict order is not sufficient for sessions with large demands. A hospital link needs 12 units at the same time. In a full cell, capacity is released in small amounts, and each amount can be taken at once by a voice call, so the large session may wait indefinitely although it is at the head of the line. The effect is known from the analysis of shared resources [13]. Lifeline therefore reserves the capacity that a session of tier T1 or T2 could already use until enough has accumulated. The reservation applies only if the zone could carry the session in principle, because otherwise an impossible session would block the zone permanently.

A simple estimate shows the size of the effect. If a cell of capacity $`C`$ is full and calls end at rate $`1/h`$ per unit, the time until $`d`$ units have been released is approximately

```math
T_d \approx -h \, \log (1 - \frac{d}{C}) \qquad (8)
```

For $`C = 40`$, $`d = 12`$, and $`h = 3`$ minutes, the estimate is 1.1 minutes. The simulation in Section 9.2 gives 1.3 minutes with reservation and about 9 minutes without it. The remaining difference is plausible because decisions are taken once per minute and because life-safety calls take precedence.

## Proofs

### Appendix A: proofs

#### Proof of Proposition 1

The admission network is the graph described in Section 6.8, in which each session $`i`$ is a terminal that is reached only through an edge of capacity $`d_i`$. A set $`A`$ of sessions is routable if a feasible flow saturates the terminal edges of all sessions in $`A`$.

*Step 1: an admitted session keeps its flow.* Suppose that a feasible flow saturates the terminal edges of all sessions in $`A`$, and that session $`k`$ is tested next. An augmenting path from the source to the terminal of $`k`$ is a simple path in the residual network and ends at that terminal. The only residual edge that leaves the terminal of a session $`j`$ in $`A`$ leads back to its zone. To use it, the path would first have to enter the terminal of $`j`$, but the edge into this terminal is saturated and does not have any residual capacity. The path therefore does not contain the terminal of $`j`$, and the flow into $`j`$ remains $`d_j`$. Within the network, the flow that serves $`j`$ may be moved to other assets.

*Step 2: the test is exact.* Starting from a feasible flow that serves $`A`$, repeated augmentation towards the terminal of $`k`$ ends either when the terminal edge is saturated or when an augmenting path does not exist. In the second case, consider the network in which only the terminals of $`A`$ and $`k`$ are present and connected to a common sink. The current flow is a maximum flow by the theorem of Ford and Fulkerson [11], because any augmenting path to the sink would have to end at $`k`$, as all other terminal edges are saturated. Its value is smaller than the sum of the demands, so the set $`A`$ together with $`k`$ is not routable. The session is hence admitted exactly if the enlarged set is routable. If it is not admitted, the partial flow is removed, and the flow that serves $`A`$ remains feasible.

*Step 3: lexicographic optimality.* Let $`y`$ be the vector produced by the algorithm, and let $`y'`$ be the vector of another routable set that is lexicographically larger. Let $`k`$ be the first position in which they differ. Then $`y_k = 0`$ and $`y’_k = 1`$, and both vectors agree on the sessions 1 to $`k - 1`$. The set of the sessions that $`y'`$ admits among 1 to $`k`$ is a subset of a routable set and is therefore routable. This set equals the set that the algorithm had admitted before position $`k`$ together with $`k`$. By Step 2, the algorithm would have admitted $`k`$, which contradicts $`y_k = 0`$. A larger vector does not exist, which completes the proof.

Demands and capacities are integers in the implementation, so the augmentation ends after a finite number of steps. With reservations, a refused session of tier T1 or T2 keeps its partial flow for the current minute, and the statement then holds for the network that is reduced by the reserved capacity.

#### Proof of Proposition 2

Let the marked callers form class 1 with load $`\rho q`$, and let the unmarked callers form class 2 with load $`\rho (1 - q)`$. Since the durations do not depend on the class or the mark, Equation (9) gives

```math
W_1 = \frac{W_0}{1 - \rho q}, \quad W_2 = \frac{W_0}{(1 - \rho q)(1 - \rho)} \qquad (21)
```

An urgent caller is marked with probability $`s`$, independently of the state of the queue. The mean wait of urgent callers is therefore

```math
W_u = s W_1 + (1 - s) W_2 = \frac{W_0 (s (1 - \rho) + 1 - s)}{(1 - \rho q)(1 - \rho)} = \frac{W_0 (1 - \rho s)}{(1 - \rho q)(1 - \rho)} \qquad (22)
```

Division by $`W_F = W_0 / (1 - \rho)`$ yields $`R_u = (1 - \rho s) / (1 - \rho q)`$. The same calculation with $`f`$ in place of $`s`$ yields $`R_o`$. Because $`\rho q < 1`$, the inequality $`R_u < 1`$ is equivalent to $`\rho s > \rho q`$ and hence to $`s > q`$. With $`q = p s + (1 - p) f`$, this is equivalent to $`(1 - p) s > (1 - p) f`$, and for $`p < 1`$ to $`s > f`$. None of the steps depends on the values of $`\rho`$, $`p`$, or $`c`$ within the stated ranges, which proves the proposition.

#### Proof of Corollary 1 and Corollary 2

Differentiation of $`R_u`$ with respect to $`s`$, with $`\partial q / \partial s = p`$, gives the numerator $`-\rho (1 - \rho q) + \rho p (1 - \rho s)`$. Inserting $`q`$ and collecting terms gives $`-\rho (1 - p)(1 - \rho f)`$. Differentiation with respect to $`f`$, with $`\partial q / \partial f = 1 - p`$, gives the numerator $`\rho (1 - p)(1 - \rho s)`$. The denominators are equal to $`(1 - \rho q)^2`$ in both cases. The negative ratio of the two derivatives is $`E_x = (1 - \rho f) / (1 - \rho s)`$, which exceeds 1 for $`s > f`$. Its derivative with respect to $`\rho`$ is $`(s - f) / (1 - \rho s)^2`$, which is positive for $`s > f`$. This proves Corollary 1.

For Corollary 2, the conservation law in Equation (11) applied to the true groups states that $`p R_u + (1 - p) R_o = 1`$, which can also be verified by insertion. The change of the expected cost per caller is

```math
\Delta = p C_u (R_u - 1) W_F + (1 - p) C_o (R_o - 1) W_F = p (C_u - C_o)(R_u - 1) W_F \qquad (23)
```

because $`(1 - p)(R_o - 1) = -p (R_u - 1)`$. The sign follows from Proposition 2.

#### Proof of Proposition 4

Let $`T_1 < T_2 < \ldots < T_n`$ be the instants at which the group receives a channel, and let $`D_i = a_i - \delta_i`$, so that $`L_i = t_i - D_i`$. A schedule assigns one request to every instant, and a request can be assigned only to an instant at which it has already arrived. The sum of the waiting times is $`\sum_k T_k - \sum_i a_i`$, which does not depend on the schedule. This proves the second statement.

For the first statement, let $`f`$ be a convex function, and consider any schedule that differs from the rule. Let $`T_k`$ be the first instant at which this happens. The rule chooses request $`i`$, whereas the schedule assigns request $`j`$ to $`T_k`$ and request $`i`$ to a later instant $`T_m`$. Both requests wait at $`T_k`$, and $`D_i \le D_j`$ by the definition of the rule. Exchange the two requests. The result is a valid schedule, because $`i`$ has arrived by $`T_k`$ and $`j`$ has arrived before $`T_m`$. The former values are $`x = T_k - D_j`$ and $`y = T_m - D_i`$, and the new values are $`x’ = T_k - D_i`$ and $`y’ = T_m - D_j`$. They satisfy $`x’ + y’ = x + y`$, and both of them lie between $`x`$ and $`y`$, because $`D_i \le D_j`$ and $`T_k < T_m`$. For a convex function, this implies $`f(x’) + f(y’) \le f(x) + f(y)`$. All other values are unchanged, so the sum has not increased, and the new schedule agrees with the rule on one more instant. After at most $`n`$ such exchanges, the schedule equals the rule up to requests with equal $`D_i`$, whose exchange does not change the values. The rule therefore minimises $`\sum_i f(L_i)`$.

With $`f(x) = x^2`$ and the constant sum of the $`L_i`$, the rule minimises the variance. The largest value is covered by the functions $`f(x) = \max(x - z, 0)`$. If $`z`$ is the largest value under any given schedule, the sum of these functions is zero for this schedule and hence also for the rule, so no value under the rule exceeds $`z`$.

The statement was also checked by enumeration. In 150 random cases with two to six callers, the order that the gateway produced was compared with every possible order, and none of them led to a smaller maximum. Experiment E29 repeated this check for the complete statement without the code of the gateway.

#### Proof of Proposition 5

Let $`s_k = S_k - S_{k-1}`$ and $`q_k = Q_k - Q_{k-1}`$ be the shares of the callers in danger and of all callers at level $`k`$, with $`S_0 = Q_0 = 0`$ and $`S_K = Q_K = 1`$. The requests of level 1 receive the first channels, those of level 2 the next ones, and so on, which implies $`B_1 \le \dots \le B_K`$. Within a level, the order is independent of the situation by assumption. A caller in danger at level $`k`$ is therefore connected at the mean time $`B_k`$, and the mean over all callers in danger is $`\sum_k s_k B_k`$. Under FCFS, the situation does not influence the position at all, so this mean equals the mean of all connection times. The set of these times is the same under both orders, because the instants at which channels become available do not depend on the order, and its mean is $`\sum_k q_k B_k`$. The gain is thus

```math
G = \sum_{k=1}^{K} (q_k - s_k) B_k = \sum_{k=1}^{K-1} (S_k - Q_k)(B_{k+1} - B_k)
```

where the second form follows from summation by parts and from $`S_K = Q_K`$. Every factor $`B_{k+1} - B_k`$ is non-negative, so $`G \ge 0`$ if $`S_k \ge Q_k`$ for all $`k`$. The waiting times have the same difference as the connection times, since the mean time of arrival of the callers in danger does not depend on the order. The distance to help changes only the order within a level, and it fulfils the assumption if the distance is independent of the situation.

#### Proof of Proposition 6

*First statement.* The durations are independent of each other and of everything that decides which call is connected. The duration of the $`m`$-th connected call can therefore be taken from the $`m`$-th place of one common sequence $`D_1, D_2, \ldots`$ under every order, without a change of the distribution of the process. Let $`n`$ be the number of waiting calls. An exponential patience does not depend on the time that a caller has already waited, so waiting calls are given up at the total rate $`n / \tau`$, whichever calls they are. Arrivals and changes of the channels do not depend on the order by assumption. Whenever a channel is free and a call waits, one call is connected and receives the next duration of the sequence. The number of waiting calls and the remaining durations of the connected calls thus develop according to the same law for every order that the statement permits. The total waiting time is the integral of $`n`$ over time, and calls are given up at the rate $`n / \tau`$. The expected values of both, and hence the mean wait and the share of callers who give up, do not depend on the order.

*Second statement.* Consider one caller and two levels $`j < k`$, and let all other calls, their durations, and the changes of the channels be the same in both cases. Let $`A_j`$ and $`A_k`$ be the sets of calls that are connected before the caller while they wait together. A call that goes ahead of level $`j`$ also goes ahead of level $`k`$, so $`A_j \subseteq A_k`$. As long as the caller waits, the calls ahead are connected as if the caller were not there. Until the moment at which the caller is connected at level $`j`$, exactly the same calls are therefore connected in both cases. At this moment, the caller at level $`k`$ is still waiting or is connected as well. The wait at level $`j`$ is consequently not longer than at level $`k`$ in every single history, and the same holds for the means. This part of the proof does not use any assumption about the distributions.

*Third statement.* Let $`s_k`$ and $`q_k`$ be the shares of callers in danger and of all callers at level $`k`$. Under FCFS, the level has no influence, so the callers of every level wait $`W_F`$ on average, and the first statement gives $`W_F = \sum_k q_k W_k`$. Whether a caller is in danger is independent of the time of the call, the durations, the patience, and the other callers, and the order within a level is independent of this property by assumption. Callers in danger at level $`k`$ therefore wait $`W_k`$ on average like all other callers of this level, and all callers in danger wait $`\sum_k s_k W_k`$. Without this independence, the step fails, because callers in danger could belong to the callers of a level who arrive at favourable or unfavourable times or who are closer to help than others. The difference is $`\sum_k (q_k - s_k) W_k`$, and summation by parts gives $`G`$ as in the proof of Proposition 5. According to the second statement, no factor $`W_{k+1} - W_k`$ is negative. Since a waiting caller gives up at the constant rate $`1 / \tau`$, the expected number of callers of any group who give up is their expected total waiting time divided by $`\tau`$, which gives the statement on the shares.

The proposition was checked by simulating the process directly (experiment E23) and with other arrivals and durations (experiment E29).

## References

1. J. C. Moskop and K. V. Iserson, “Triage in Medicine, Part II: Underlying Values and Principles,” *Annals of Emergency Medicine*, vol. 49, no. 3, pp. 282–287, 2007, doi: 10.1016/j.annemergmed.2006.07.012.
2. N. Daniels and J. Sabin, “Limits to Health Care: Fair Procedures, Democratic Deliberation, and the Legitimacy Problem for Insurers,” *Philosophy & Public Affairs*, vol. 26, no. 4, pp. 303–350, 1997, doi: 10.1111/j.1088-4963.1997.tb00082.x.
3. A. Cobham, “Priority Assignment in Waiting Line Problems,” *Journal of the Operations Research Society of America*, vol. 2, no. 1, pp. 70–76, 1954, doi: 10.1287/opre.2.1.70.
4. O. Kella and U. Yechiali, “Waiting times in the non-preemptive priority M/M/c queue,” *Communications in Statistics. Stochastic Models*, vol. 1, no. 2, pp. 257–262, 1985, doi: 10.1080/15326348508807014.
5. J. F. Shortle, J. M. Thompson, D. Gross, and C. M. Harris, *Fundamentals of Queueing Theory*, 5th ed. Hoboken, NJ, USA: Wiley, 2018, doi: 10.1002/9781119453765.
6. L. Kleinrock, “A conservation law for a wide class of queueing disciplines,” *Naval Research Logistics Quarterly*, vol. 12, no. 2, pp. 181–192, 1965, doi: 10.1002/nav.3800120206.
7. E. R. Frykberg and J. J. Tepas, “Terrorist bombings: Lessons learned from Belfast to Beirut,” *Annals of Surgery*, vol. 208, no. 5, pp. 569–576, 1988, doi: 10.1097/00000658-198811000-00005.
8. A. W. Marshall, I. Olkin, and B. C. Arnold, *Inequalities: Theory of Majorization and Its Applications*, 2nd ed. New York, NY, USA: Springer, 2011, doi: 10.1007/978-0-387-68276-1.
9. W. A. Horn, “Some simple scheduling algorithms,” *Naval Research Logistics Quarterly*, vol. 21, no. 1, pp. 177–185, 1974, doi: 10.1002/nav.3800210113.
10. J. R. Jackson, “Some problems in queueing with dynamic priorities,” *Naval Research Logistics Quarterly*, vol. 7, no. 3, pp. 235–249, 1960, doi: 10.1002/nav.3800070304.
11. L. R. Ford and D. R. Fulkerson, “Maximal Flow Through a Network,” *Canadian Journal of Mathematics*, vol. 8, pp. 399–404, 1956, doi: 10.4153/cjm-1956-045-5.
12. J. Edmonds and R. M. Karp, “Theoretical Improvements in Algorithmic Efficiency for Network Flow Problems,” *Journal of the ACM*, vol. 19, no. 2, pp. 248–264, 1972, doi: 10.1145/321694.321699.
13. J. Kaufman, “Blocking in a Shared Resource Environment,” *IEEE Transactions on Communications*, vol. 29, no. 10, pp. 1474–1481, 1981, doi: 10.1109/tcom.1981.1094894.
